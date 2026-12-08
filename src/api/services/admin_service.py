from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import update, func, select
from sqlalchemy.orm import Session

from src.api.errors import ApiError, ConflictError, NotFoundError, ValidationError
from src.api.services.account_service import deletion_deadline
from src.api.services.dashboard_service import PORTUGUESE_MONTHS
from src.database.connection import SessionLocal
from src.database.models import (
    AccountStatus,
    Estabelecimento,
    ImportSource,
    ImportStatus,
    ItemNotaFiscal,
    NfceImport,
    NotaFiscal,
    Produto,
    Usuario,
    UserRole,
)

PERIOD_7D = "7d"
PERIOD_30D = "30d"
PERIOD_MONTH = "mes"
PERIOD_YEAR = "ano"
PERIOD_ALL = "geral"
VALID_PERIODS = (PERIOD_7D, PERIOD_30D, PERIOD_MONTH, PERIOD_YEAR, PERIOD_ALL)

WEEKDAY_LABELS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
MONTH_ABBR = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
    7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
}
MAX_HISTORY_BUCKETS = 12
TOP_PRODUTOS_LIMIT = 10
TOP_REDES_LIMIT = 5
LOGS_LIMIT = 15

FINAL_IMPORT_STATUSES = (
    ImportStatus.COMPLETED.value,
    ImportStatus.FAILED.value,
    ImportStatus.EXPIRED.value,
)

KPI_DESCRIPTIONS = {
    "citizens": "Total de usuários cadastrados e novas contas criadas no período.",
    "receipts": "Total de notas fiscais e cupons de compra importados na plataforma.",
    "items": "Quantidade de produtos individuais registrados a partir das notas.",
    "volume": "Soma do valor financeiro total de todas as compras registradas.",
    "stability": "Percentual de sucesso e tempo médio para consultar e importar notas na SEFAZ.",
}

# Sufixo do trendLabel dos KPIs, alinhado ao mockAdminData.
TREND_PERIOD_SUFFIX = {
    PERIOD_7D: "nos 7 dias",
    PERIOD_30D: "no período",
    PERIOD_MONTH: "no mês",
    PERIOD_YEAR: "no ano",
}

# Texto de comparação da estabilidade, alinhado ao mock.
STABILITY_COMPARE_SUFFIX = {
    PERIOD_7D: "vs semana anterior",
    PERIOD_30D: "vs período anterior",
    PERIOD_MONTH: "vs mês anterior",
    PERIOD_YEAR: "vs ano anterior",
}

CHANNEL_LABELS = {
    ImportSource.QR_CODE.value: ("QR Code", "var(--brand-green)"),
    ImportSource.PHOTO.value: ("Foto / Arquivo", "var(--brand-blue-light)"),
    ImportSource.MANUAL.value: ("Chave Digitada", "var(--warning)"),
}
UNKNOWN_SLICE_COLOR = "var(--text-muted)"
EMPTY_SLICE_COLOR = "var(--border-color)"

# Codigos tPag (grupo YA da NFC-e) agrupados no rotulo exibido no grafico.
PAYMENT_TPAG_LABELS = {
    "01": "Dinheiro",
    "02": "Cheque",
    "03": "Cartão de Crédito",
    "04": "Cartão de Débito",
    "05": "Crédito em Loja",
    "10": "Vale Alimentação",
    "11": "Vale Refeição",
    "12": "Vale Presente",
    "13": "Vale Combustível",
    "15": "Boleto Bancário",
    "16": "Depósito Bancário",
    "17": "Pix",
    "18": "Transferência / Carteira Digital",
    "19": "Cashback / Fidelidade",
    "20": "Pix",
    "21": "Crédito em Loja",
    "22": "Outros",
    "90": "Sem Pagamento",
    "99": "Outros",
}

PAYMENT_COLORS = {
    "Pix": "var(--brand-blue-light)",
    "Cartão de Crédito": "#ec4899",
    "Cartão de Débito": "#8b5cf6",
    "Cartão (tipo não informado)": "#f472b6",
    "Dinheiro": "var(--brand-green)",
    "Vale Alimentação": "var(--warning)",
    "Vale Refeição": "#f97316",
    "Vale Presente": "#eab308",
    "Vale Combustível": "#b45309",
    "Crédito em Loja": "#14b8a6",
    "Cheque": "#94a3b8",
    "Boleto Bancário": "#0ea5e9",
    "Depósito Bancário": "#6366f1",
    "Transferência / Carteira Digital": "#22d3ee",
    "Cashback / Fidelidade": "#84cc16",
    "Sem Pagamento": "#475569",
    "Outros": "#c084fc",
    "Não informado": UNKNOWN_SLICE_COLOR,
}


@dataclass(frozen=True)
class Bucket:
    label: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class PeriodWindow:
    key: str
    label: str
    mes_ano: str
    janela_label: str
    bucket_label: str
    start: datetime | None
    end: datetime
    previous_start: datetime | None
    previous_end: datetime | None
    buckets: tuple[Bucket, ...]

    @property
    def has_previous(self) -> bool:
        return self.previous_start is not None and self.previous_end is not None


def normalize_period(period: str | None) -> str:
    if not period:
        return PERIOD_30D
    normalized = period.strip().lower()
    if normalized not in VALID_PERIODS:
        raise ValidationError(
            code="INVALID_PERIOD",
            message="Período informado é inválido.",
            details={"field": "period", "allowed": ", ".join(VALID_PERIODS)},
        )
    return normalized


def _start_of_day(moment: datetime) -> datetime:
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


def _start_of_month(moment: datetime) -> datetime:
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _add_month(moment: datetime) -> datetime:
    if moment.month == 12:
        return moment.replace(year=moment.year + 1, month=1)
    return moment.replace(month=moment.month + 1)


def _daily_buckets(start: datetime, end: datetime) -> tuple[Bucket, ...]:
    buckets: list[Bucket] = []
    cursor = start
    while cursor < end:
        next_cursor = cursor + timedelta(days=1)
        buckets.append(Bucket(label=WEEKDAY_LABELS[cursor.weekday()], start=cursor, end=next_cursor))
        cursor = next_cursor
    return tuple(buckets)


def _weekly_buckets(start: datetime, end: datetime) -> tuple[Bucket, ...]:
    buckets: list[Bucket] = []
    cursor = start
    index = 1
    while cursor < end:
        next_cursor = min(cursor + timedelta(days=7), end)
        buckets.append(Bucket(label=f"Semana {index}", start=cursor, end=next_cursor))
        cursor = next_cursor
        index += 1
    return tuple(buckets)


def _monthly_buckets(start: datetime, end: datetime) -> tuple[Bucket, ...]:
    buckets: list[Bucket] = []
    cursor = _start_of_month(start)
    while cursor < end:
        next_cursor = _add_month(cursor)
        label = MONTH_ABBR[cursor.month]
        if start.year != end.year or cursor.year != end.year:
            label = f"{label}/{str(cursor.year)[-2:]}"
        buckets.append(Bucket(label=label, start=cursor, end=min(next_cursor, end)))
        cursor = next_cursor
    return tuple(buckets[-MAX_HISTORY_BUCKETS:])


def _format_date(moment: datetime) -> str:
    return moment.strftime("%d/%m/%Y")


def _format_date_short(moment: datetime) -> str:
    """Dia/mês sem ano — formato do subtítulo do mock (ex.: 24/10)."""
    return moment.strftime("%d/%m")


def _yearly_buckets(start: datetime, end: datetime) -> tuple[Bucket, ...]:
    buckets: list[Bucket] = []
    year = start.year
    while datetime(year, 1, 1) < end:
        year_start = datetime(year, 1, 1)
        year_end = datetime(year + 1, 1, 1)
        buckets.append(
            Bucket(
                label=str(year),
                start=max(year_start, start),
                end=min(year_end, end),
            )
        )
        year += 1
    return tuple(buckets)

def _parse_month_ref(month: str | None, fallback: datetime) -> datetime:
    """Interpreta YYYY-MM; em caso de invalido, usa o mes do fallback."""
    if not month:
        return fallback
    try:
        year_s, month_s = month.strip().split("-", 1)
        year_i = int(year_s)
        month_i = int(month_s)
        if month_i < 1 or month_i > 12:
            raise ValueError("mes fora do intervalo")
        return fallback.replace(year=year_i, month=month_i, day=1, hour=0, minute=0, second=0, microsecond=0)
    except (TypeError, ValueError):
        raise ValidationError(
            code="INVALID_MONTH",
            message="Mes informado e invalido. Use o formato YYYY-MM.",
            details={"field": "month", "value": month or ""},
        )


def _parse_year_ref(year: str | None, fallback: datetime) -> datetime:
    """Interpreta YYYY; em caso de invalido, usa o ano do fallback."""
    if not year:
        return fallback
    try:
        year_i = int(year.strip())
        if year_i < 2000 or year_i > 2100:
            raise ValueError("ano fora do intervalo")
        return fallback.replace(year=year_i, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    except (TypeError, ValueError):
        raise ValidationError(
            code="INVALID_YEAR",
            message="Ano informado e invalido. Use o formato YYYY.",
            details={"field": "year", "value": year or ""},
        )


def _resolve_window(
    period: str,
    now: datetime,
    earliest: datetime | None,
    *,
    month: str | None = None,
    year: str | None = None,
) -> PeriodWindow:
    end = now
    mes_ano = f"{PORTUGUESE_MONTHS[now.month]} {now.year}"

    if period == PERIOD_7D:
        start = _start_of_day(now) - timedelta(days=6)
        previous_start = start - timedelta(days=7)
        return PeriodWindow(
            key=period,
            label="Últimos 7 dias",
            mes_ano=mes_ano,
            janela_label=f"{_format_date_short(start)} a {_format_date(now)}",
            bucket_label="Dia",
            start=start,
            end=end,
            previous_start=previous_start,
            previous_end=start,
            buckets=_daily_buckets(start, _start_of_day(now) + timedelta(days=1)),
        )

    if period == PERIOD_30D:
        start = _start_of_day(now) - timedelta(days=29)
        previous_start = start - timedelta(days=30)
        return PeriodWindow(
            key=period,
            label="Últimos 30 dias",
            mes_ano=mes_ano,
            janela_label=f"{_format_date_short(start)} a {_format_date(now)}",
            bucket_label="Semana",
            start=start,
            end=end,
            previous_start=previous_start,
            previous_end=start,
            buckets=_weekly_buckets(start, _start_of_day(now) + timedelta(days=1)),
        )

    if period == PERIOD_MONTH:
        anchor = _parse_month_ref(month, now)
        start = _start_of_month(anchor)
        month_end = _add_month(start)
        is_current_month = start.year == now.year and start.month == now.month
        # Mes atual: ate agora; mes passado: janela fechada no fim do mes.
        window_end = now if is_current_month else month_end
        bucket_end = (_start_of_day(now) + timedelta(days=1)) if is_current_month else month_end
        previous_end = start
        previous_start = _start_of_month(start - timedelta(days=1))
        label_mes = f"{PORTUGUESE_MONTHS[start.month]} {start.year}"
        return PeriodWindow(
            key=period,
            label="Mês a Mês",
            mes_ano=label_mes,
            janela_label=f"{PORTUGUESE_MONTHS[start.month]}/{start.year}",
            bucket_label="Semana",
            start=start,
            end=window_end,
            previous_start=previous_start,
            previous_end=previous_end,
            buckets=_weekly_buckets(start, bucket_end),
        )

    if period == PERIOD_YEAR:
        anchor = _parse_year_ref(year, now)
        start = anchor.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        year_end = start.replace(year=start.year + 1)
        window_end = now if start.year == now.year else year_end
        previous_start = start.replace(year=start.year - 1)
        return PeriodWindow(
            key=period,
            label="Ano a Ano",
            mes_ano=f"Ano {start.year}",
            janela_label=f"Ano {start.year} (vs {previous_start.year})",
            bucket_label="Mês",
            start=start,
            end=window_end,
            previous_start=previous_start,
            previous_end=start,
            buckets=_monthly_buckets(start, year_end if start.year != now.year else _add_month(_start_of_month(now))),
        )

    history_start = (earliest or now).replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    bucket_end = _add_month(_start_of_month(now))
    return PeriodWindow(
        key=PERIOD_ALL,
        label="Geral (Todo o Histórico)",
        mes_ano="Todo o Histórico",
        janela_label=f"Desde {history_start.year}",
        bucket_label="Ano",
        start=None,
        end=end,
        previous_start=None,
        previous_end=None,
        buckets=_yearly_buckets(history_start, bucket_end),
    )


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _decimal(value: float, places: int = 1) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def _format_quantity(value: int) -> str:
    if abs(value) >= 1_000_000:
        return f"{_decimal(value / 1_000_000)} mi"
    return _thousands(value)


def _format_money(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"R$ {_decimal(value / 1_000_000)} mi"
    inteiro, _, centavos = f"{value:,.2f}".partition(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def _format_seconds(value: float) -> str:
    if value >= 60:
        minutos = int(value // 60)
        segundos = int(value % 60)
        return f"{minutos}min {segundos}s"
    return f"{_decimal(value)}s"


def _direction(current: float, previous: float) -> str:
    return "up" if current >= previous else "down"


def _apply_window(stmt, column, start: datetime | None, end: datetime | None):
    if start is not None:
        stmt = stmt.where(column >= start)
    if end is not None:
        stmt = stmt.where(column < end)
    return stmt


def _count_usuarios(session: Session, start: datetime | None, end: datetime | None) -> int:
    stmt = _apply_window(select(func.count()).select_from(Usuario), Usuario.created_at, start, end)
    return int(session.execute(stmt).scalar() or 0)


def _count_notas(session: Session, start: datetime | None, end: datetime | None) -> int:
    stmt = _apply_window(select(func.count()).select_from(NotaFiscal), NotaFiscal.created_at, start, end)
    return int(session.execute(stmt).scalar() or 0)


def _count_itens(session: Session, start: datetime | None, end: datetime | None) -> int:
    stmt = select(func.count()).select_from(ItemNotaFiscal).join(
        NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id
    )
    return int(session.execute(_apply_window(stmt, NotaFiscal.created_at, start, end)).scalar() or 0)


def _sum_volume(session: Session, start: datetime | None, end: datetime | None) -> float:
    stmt = select(func.coalesce(func.sum(NotaFiscal.valor_total_nota), 0.0))
    return float(session.execute(_apply_window(stmt, NotaFiscal.created_at, start, end)).scalar() or 0.0)


def _scraper_stats(
    session: Session, start: datetime | None, end: datetime | None
) -> tuple[float | None, float | None, int]:
    """Taxa de sucesso (%), tempo medio das importacoes concluidas (s) e total finalizado."""
    stmt = select(NfceImport.status, NfceImport.created_at, NfceImport.finished_at).where(
        NfceImport.status.in_(FINAL_IMPORT_STATUSES)
    )
    rows = session.execute(_apply_window(stmt, NfceImport.created_at, start, end)).all()
    if not rows:
        return None, None, 0

    completed = [row for row in rows if row.status == ImportStatus.COMPLETED.value]
    success_rate = len(completed) / len(rows) * 100
    durations = [
        (row.finished_at - row.created_at).total_seconds()
        for row in completed
        if row.finished_at and row.created_at
    ]
    avg_duration = sum(durations) / len(durations) if durations else None
    return success_rate, avg_duration, len(rows)


def _build_kpis(session: Session, window: PeriodWindow) -> list[dict[str, object]]:
    previous = (window.previous_start, window.previous_end) if window.has_previous else (None, None)

    usuarios_total = _count_usuarios(session, None, None)
    usuarios_periodo = _count_usuarios(session, window.start, window.end)
    usuarios_anterior = _count_usuarios(session, *previous) if window.has_previous else 0

    notas_total = _count_notas(session, None, None)
    notas_periodo = _count_notas(session, window.start, window.end)
    notas_anterior = _count_notas(session, *previous) if window.has_previous else 0

    itens_total = _count_itens(session, None, None)
    itens_periodo = _count_itens(session, window.start, window.end)
    itens_anterior = _count_itens(session, *previous) if window.has_previous else 0

    volume_total = _sum_volume(session, None, None)
    volume_periodo = _sum_volume(session, window.start, window.end)
    volume_anterior = _sum_volume(session, *previous) if window.has_previous else 0.0

    taxa, tempo_medio, finalizados = _scraper_stats(session, window.start, window.end)
    taxa_anterior, _, finalizados_anteriores = (
        _scraper_stats(session, *previous) if window.has_previous else (None, None, 0)
    )

    trend_suffix = TREND_PERIOD_SUFFIX.get(window.key, "no período")
    is_geral = window.key == PERIOD_ALL

    if taxa is None:
        estabilidade_valor = "—"
        estabilidade_trend = "Nenhuma importação finalizada no período" if not is_geral else "Média histórica"
        estabilidade_direcao = "down"
    else:
        estabilidade_valor = f"{_decimal(taxa)}%"
        if is_geral:
            estabilidade_trend = "Média histórica"
            estabilidade_direcao = "up" if taxa >= 90 else "down"
        elif taxa_anterior is None or finalizados_anteriores == 0:
            estabilidade_trend = f"{_thousands(finalizados)} importações finalizadas"
            estabilidade_direcao = "up" if taxa >= 90 else "down"
        else:
            delta_pp = taxa - taxa_anterior
            sinal = "+" if delta_pp >= 0 else "-"
            compare = STABILITY_COMPARE_SUFFIX.get(window.key, "vs período anterior")
            estabilidade_trend = f"{sinal}{_decimal(abs(delta_pp))}% {compare}"
            estabilidade_direcao = _direction(taxa, taxa_anterior)

    if is_geral:
        citizens_trend = "Total acumulado"
        receipts_trend = "Total acumulado"
        items_trend = "Total acumulado"
        volume_trend = "Total acumulado"
    else:
        citizens_trend = f"+{_format_quantity(usuarios_periodo)} {trend_suffix}"
        receipts_trend = f"+{_format_quantity(notas_periodo)} {trend_suffix}"
        items_trend = f"+{_format_quantity(itens_periodo)} {trend_suffix}"
        volume_trend = f"+{_format_money(volume_periodo)} {trend_suffix}"

    return [
        {
            "id": "citizens",
            "icon": "citizens",
            "label": "Usuários Cadastrados",
            "value": _format_quantity(usuarios_total),
            "trendLabel": citizens_trend,
            "trendDirection": _direction(usuarios_periodo, usuarios_anterior) if not is_geral else "up",
            "description": KPI_DESCRIPTIONS["citizens"],
        },
        {
            "id": "receipts",
            "icon": "receipts",
            "label": "Notas Fiscais Importadas",
            "value": _format_quantity(notas_total),
            "trendLabel": receipts_trend,
            "trendDirection": _direction(notas_periodo, notas_anterior) if not is_geral else "up",
            "description": KPI_DESCRIPTIONS["receipts"],
        },
        {
            "id": "items",
            "icon": "items",
            "label": "Itens Digitalizados",
            "value": _format_quantity(itens_total),
            "trendLabel": items_trend,
            "trendDirection": _direction(itens_periodo, itens_anterior) if not is_geral else "up",
            "description": KPI_DESCRIPTIONS["items"],
        },
        {
            "id": "volume",
            "icon": "volume",
            "label": "Volume Financeiro Rastreado",
            "value": _format_money(volume_total),
            "trendLabel": volume_trend,
            "trendDirection": _direction(volume_periodo, volume_anterior) if not is_geral else "up",
            "description": KPI_DESCRIPTIONS["volume"],
        },
        {
            "id": "stability",
            "icon": "stability",
            "label": "Desempenho da Coleta",
            "value": estabilidade_valor,
            "trendLabel": estabilidade_trend,
            "trendDirection": estabilidade_direcao,
            "extraMetric": {
                "label": "Tempo Médio",
                "value": _format_seconds(tempo_medio) if tempo_medio is not None else "—",
            },
            "description": KPI_DESCRIPTIONS["stability"],
        },
    ]


def _build_growth(session: Session, window: PeriodWindow) -> list[dict[str, object]]:
    if not window.buckets:
        return []

    first_start = window.buckets[0].start
    last_end = window.buckets[-1].end

    usuarios_base = _count_usuarios(session, None, first_start)
    notas_base = _count_notas(session, None, first_start)

    usuarios_datas = session.execute(
        _apply_window(select(Usuario.created_at), Usuario.created_at, first_start, last_end)
    ).scalars().all()
    notas_datas = session.execute(
        _apply_window(select(NotaFiscal.created_at), NotaFiscal.created_at, first_start, last_end)
    ).scalars().all()

    pontos: list[dict[str, object]] = []
    usuarios_acumulado = usuarios_base
    notas_acumulado = notas_base
    for bucket in window.buckets:
        usuarios_acumulado += sum(1 for data in usuarios_datas if bucket.start <= data < bucket.end)
        notas_acumulado += sum(1 for data in notas_datas if bucket.start <= data < bucket.end)
        pontos.append(
            {"semana": bucket.label, "usuarios": usuarios_acumulado, "notas": notas_acumulado}
        )
    return pontos


def _build_scraper_performance(session: Session, window: PeriodWindow) -> list[dict[str, object]]:
    if not window.buckets:
        return []

    first_start = window.buckets[0].start
    last_end = window.buckets[-1].end

    stmt = select(NfceImport.status, NfceImport.created_at).where(
        NfceImport.status.in_(FINAL_IMPORT_STATUSES)
    )
    rows = session.execute(_apply_window(stmt, NfceImport.created_at, first_start, last_end)).all()

    resultado: list[dict[str, object]] = []
    for bucket in window.buckets:
        do_bucket = [row for row in rows if bucket.start <= row.created_at < bucket.end]
        resultado.append(
            {
                "dia": bucket.label,
                "completed": sum(1 for row in do_bucket if row.status == ImportStatus.COMPLETED.value),
                "expired": sum(1 for row in do_bucket if row.status == ImportStatus.EXPIRED.value),
                "failed": sum(1 for row in do_bucket if row.status == ImportStatus.FAILED.value),
            }
        )
    return resultado


def _build_top_produtos(session: Session, window: PeriodWindow) -> list[dict[str, object]]:
    ocorrencias = func.count(ItemNotaFiscal.id).label("ocorrencias")
    preco_medio = func.avg(ItemNotaFiscal.valor_unitario).label("preco_medio")
    stmt = (
        select(Produto.id, Produto.descricao, ocorrencias, preco_medio)
        .join(ItemNotaFiscal, ItemNotaFiscal.id_produto == Produto.id)
        .join(NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id)
        .group_by(Produto.id, Produto.descricao)
        .order_by(ocorrencias.desc())
        .limit(TOP_PRODUTOS_LIMIT)
    )
    rows = session.execute(_apply_window(stmt, NotaFiscal.created_at, window.start, window.end)).all()
    if not rows:
        return []

    precos_anteriores: dict[int, float] = {}
    if window.has_previous:
        anterior_stmt = (
            select(ItemNotaFiscal.id_produto, func.avg(ItemNotaFiscal.valor_unitario))
            .join(NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id)
            .where(ItemNotaFiscal.id_produto.in_([row.id for row in rows]))
            .group_by(ItemNotaFiscal.id_produto)
        )
        precos_anteriores = {
            produto_id: float(media)
            for produto_id, media in session.execute(
                _apply_window(
                    anterior_stmt, NotaFiscal.created_at, window.previous_start, window.previous_end
                )
            ).all()
            if media is not None
        }

    historicos = _top_produtos_historico(session, window, [row.id for row in rows])

    produtos: list[dict[str, object]] = []
    for row in rows:
        atual = float(row.preco_medio or 0.0)
        anterior = precos_anteriores.get(row.id)
        variacao = ((atual - anterior) / anterior * 100) if anterior else 0.0
        produtos.append(
            {
                "nome": row.descricao,
                "precoMedio": round(atual, 2),
                "variacaoPercentual": round(variacao, 1),
                "ocorrencias": int(row.ocorrencias or 0),
                "historico": historicos.get(row.id, []),
            }
        )
    return produtos


def _top_produtos_historico(
    session: Session, window: PeriodWindow, produto_ids: list[int]
) -> dict[int, list[dict[str, object]]]:
    """Preço médio de cada produto em cada bucket do período (os mesmos do
    gráfico de adesão). Buckets sem compra do produto ficam de fora."""
    if not produto_ids or not window.buckets:
        return {}

    stmt = (
        select(ItemNotaFiscal.id_produto, NotaFiscal.created_at, ItemNotaFiscal.valor_unitario)
        .join(NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id)
        .where(ItemNotaFiscal.id_produto.in_(produto_ids))
    )
    rows = session.execute(
        _apply_window(stmt, NotaFiscal.created_at, window.buckets[0].start, window.buckets[-1].end)
    ).all()

    precos: dict[tuple[int, int], list[float]] = {}
    for produto_id, criado_em, preco in rows:
        if preco is None:
            continue
        for indice, bucket in enumerate(window.buckets):
            if bucket.start <= criado_em < bucket.end:
                precos.setdefault((produto_id, indice), []).append(float(preco))
                break

    historicos: dict[int, list[dict[str, object]]] = {}
    for produto_id in produto_ids:
        pontos = []
        for indice, bucket in enumerate(window.buckets):
            valores = precos.get((produto_id, indice))
            if valores:
                pontos.append(
                    {"periodo": bucket.label, "precoMedio": round(sum(valores) / len(valores), 2)}
                )
        historicos[produto_id] = pontos
    return historicos


def _build_alcance(session: Session, window: PeriodWindow) -> dict[str, object]:
    from src.api.services.geocode_service import ensure_coords_batch, format_address

    notas_count = func.count(NotaFiscal.id).label("notas_count")
    stmt = (
        select(Estabelecimento.cidade, Estabelecimento.nome_fantasia, notas_count)
        .join(NotaFiscal, NotaFiscal.estabelecimento_id == Estabelecimento.id)
        .group_by(Estabelecimento.cidade, Estabelecimento.nome_fantasia)
        .order_by(notas_count.desc())
    )
    rows = session.execute(_apply_window(stmt, NotaFiscal.created_at, window.start, window.end)).all()

    cidades: dict[str, int] = {}
    redes: dict[str, int] = {}
    for cidade, nome_fantasia, quantidade in rows:
        if cidade:
            cidades[cidade] = cidades.get(cidade, 0) + int(quantidade or 0)
        if nome_fantasia:
            redes[nome_fantasia] = redes.get(nome_fantasia, 0) + int(quantidade or 0)

    redes_lideres = [nome for nome, _ in sorted(redes.items(), key=lambda item: item[1], reverse=True)][
        :TOP_REDES_LIMIT
    ]

    if cidades:
        cidade_lider, notas_lider = max(cidades.items(), key=lambda item: item[1])
        nota = f"{cidade_lider} lidera no período com {_thousands(notas_lider)} notas cadastradas"
    else:
        nota = "Nenhuma nota cadastrada no período selecionado"

    # Pontos no mapa: estabelecimentos com notas no período (coords persistidas/geocodificadas).
    pontos_stmt = (
        select(Estabelecimento, notas_count)
        .join(NotaFiscal, NotaFiscal.estabelecimento_id == Estabelecimento.id)
        .group_by(Estabelecimento.id)
        .order_by(notas_count.desc())
    )
    pontos_rows = session.execute(
        _apply_window(pontos_stmt, NotaFiscal.created_at, window.start, window.end)
    ).all()

    estabelecimentos = [est for est, _count in pontos_rows]
    refreshed: dict[int, Estabelecimento] = {}
    if estabelecimentos:
        ensure_coords_batch(session, estabelecimentos)
        for est in estabelecimentos:
            loaded = session.get(Estabelecimento, est.id)
            if loaded is not None:
                refreshed[est.id] = loaded

    pontos: list[dict[str, object]] = []
    for est, quantidade in pontos_rows:
        est = refreshed.get(est.id, est)
        if est.latitude is None or est.longitude is None:
            continue
        pontos.append(
            {
                "estabelecimentoId": est.id,
                "nome": est.nome_fantasia or est.razao_social,
                "cidade": est.cidade,
                "estado": est.estado,
                "endereco": format_address(est.logradouro, est.bairro, est.cidade, est.estado),
                "latitude": float(est.latitude),
                "longitude": float(est.longitude),
                "notasCount": int(quantidade or 0),
            }
        )

    return {
        "totalCidades": len(cidades),
        "redesMonitoradas": len(redes),
        "redesLideres": redes_lideres,
        "nota": nota,
        "pontos": pontos,
    }


def _to_slices(contagens: dict[str, int], cores: dict[str, str]) -> list[dict[str, object]]:
    total = sum(contagens.values())
    if total == 0:
        return [{"label": "Sem dados no período", "percentual": 100, "color": EMPTY_SLICE_COLOR}]

    ordenadas = [item for item in sorted(contagens.items(), key=lambda item: item[1], reverse=True) if item[1] > 0]
    slices = [
        {
            "label": label,
            "percentual": round(quantidade / total * 100, 1),
            "color": cores.get(label, UNKNOWN_SLICE_COLOR),
        }
        for label, quantidade in ordenadas
    ]

    # O donut e desenhado com conic-gradient, entao a soma precisa fechar em 100%.
    # O residuo do arredondamento vai para a maior fatia, onde 0,1 p.p. e imperceptivel.
    residuo = round(100 - sum(float(fatia["percentual"]) for fatia in slices), 1)
    if residuo and slices:
        slices[0]["percentual"] = round(float(slices[0]["percentual"]) + residuo, 1)
    return slices


def _sem_acento(texto: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(char)
    )


def _normalize_meio_pagamento(valor: str | None) -> str:
    """Converte o meio de pagamento gravado pelo parser ("17 - PIX Dinâmico",
    "Cartão de Débito", ...) no rótulo exibido no gráfico de formas de pagamento."""
    if not valor or not valor.strip():
        return "Não informado"

    codigo = re.match(r"^\s*(\d{1,2})(?:\s*-|\s*$)", valor)
    if codigo:
        label = PAYMENT_TPAG_LABELS.get(codigo.group(1).zfill(2))
        if label:
            return label

    texto = _sem_acento(valor.lower())
    if "pix" in texto or "pagamento instantaneo" in texto:
        return "Pix"
    if "loja" in texto and "credito" in texto:
        return "Crédito em Loja"
    if "debito" in texto:
        return "Cartão de Débito"
    if "credito" in texto:
        return "Cartão de Crédito"
    if "cart" in texto:
        return "Cartão (tipo não informado)"
    if "dinheiro" in texto or "especie" in texto:
        return "Dinheiro"
    if "vale" in texto or "alimenta" in texto or "refei" in texto:
        if "refei" in texto:
            return "Vale Refeição"
        if "presente" in texto:
            return "Vale Presente"
        if "combust" in texto:
            return "Vale Combustível"
        return "Vale Alimentação"
    if "cheque" in texto:
        return "Cheque"
    if "boleto" in texto:
        return "Boleto Bancário"
    if "deposito" in texto:
        return "Depósito Bancário"
    if "transfer" in texto or "carteira" in texto:
        return "Transferência / Carteira Digital"
    if "cashback" in texto or "fidelidade" in texto:
        return "Cashback / Fidelidade"
    if "sem pagamento" in texto:
        return "Sem Pagamento"
    return "Outros"


def _build_telemetria(session: Session, window: PeriodWindow) -> dict[str, object]:
    canais_stmt = select(NfceImport.source, func.count(NfceImport.id)).group_by(NfceImport.source)
    canais_rows = session.execute(
        _apply_window(canais_stmt, NfceImport.created_at, window.start, window.end)
    ).all()

    canais: dict[str, int] = {}
    cores_canais: dict[str, str] = {}
    for source, quantidade in canais_rows:
        label, cor = CHANNEL_LABELS.get(source or "", ("Não informado", UNKNOWN_SLICE_COLOR))
        canais[label] = canais.get(label, 0) + int(quantidade or 0)
        cores_canais[label] = cor

    pagamentos_stmt = select(NotaFiscal.meio_pagamento, func.count(NotaFiscal.id)).group_by(
        NotaFiscal.meio_pagamento
    )
    pagamentos_rows = session.execute(
        _apply_window(pagamentos_stmt, NotaFiscal.created_at, window.start, window.end)
    ).all()

    pagamentos: dict[str, int] = {}
    for meio, quantidade in pagamentos_rows:
        label = _normalize_meio_pagamento(meio)
        pagamentos[label] = pagamentos.get(label, 0) + int(quantidade or 0)

    gtin_stmt = (
        select(Produto.sem_gtin, func.count(func.distinct(Produto.id)))
        .join(ItemNotaFiscal, ItemNotaFiscal.id_produto == Produto.id)
        .join(NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id)
        .group_by(Produto.sem_gtin)
    )
    gtin_rows = session.execute(
        _apply_window(gtin_stmt, NotaFiscal.created_at, window.start, window.end)
    ).all()

    com_gtin = 0
    sem_gtin = 0
    for flag, quantidade in gtin_rows:
        if flag:
            sem_gtin += int(quantidade or 0)
        else:
            com_gtin += int(quantidade or 0)

    total_produtos = com_gtin + sem_gtin
    if total_produtos:
        percentual_com_gtin = round(com_gtin / total_produtos * 100)
        percentual_sem_gtin = 100 - percentual_com_gtin
    else:
        percentual_com_gtin = 0
        percentual_sem_gtin = 0

    return {
        "canaisImportacao": _to_slices(canais, cores_canais),
        "meiosPagamento": _to_slices(pagamentos, PAYMENT_COLORS),
        "qualidadeCatalogo": {
            "comGtin": percentual_com_gtin,
            "semGtin": percentual_sem_gtin,
            "produtosCatalogados": total_produtos,
        },
    }


def _classify_log(status: str, error_message: str | None) -> str:
    mensagem = (error_message or "").lower()
    if "limite de tentativas" in mensagem:
        return "limite_captcha"
    if "timeout" in mensagem or "tempo" in mensagem:
        return "timeout_sefaz"
    if status == ImportStatus.EXPIRED.value:
        return "captcha_expirado"
    return "scraper_falha"


def _mask_access_key(access_key: str) -> str:
    if len(access_key) < 10:
        return "NFC-e ***"
    return f"NFC-e {access_key[:6]}...{access_key[-4:]}"


def _build_logs(session: Session, window: PeriodWindow) -> list[dict[str, object]]:
    stmt = (
        select(NfceImport)
        .where(NfceImport.status.in_((ImportStatus.FAILED.value, ImportStatus.EXPIRED.value)))
        .order_by(NfceImport.created_at.desc())
        .limit(LOGS_LIMIT)
    )
    rows = session.execute(
        _apply_window(stmt, NfceImport.created_at, window.start, window.end)
    ).scalars().all()

    return [
        {
            "importId": row.id,
            "dataHora": (row.finished_at or row.updated_at or row.created_at).strftime("%d/%m/%Y %H:%M"),
            "idNota": _mask_access_key(row.access_key),
            "tentativas": row.attempts,
            "erro": row.error_message or "Falha não detalhada pelo robô",
            "status": _classify_log(row.status, row.error_message),
        }
        for row in rows
    ]


def get_admin_dashboard(
    period: str | None,
    *,
    month: str | None = None,
    year: str | None = None,
) -> dict[str, object]:
    normalized = normalize_period(period)
    session = SessionLocal()
    try:
        earliest = session.execute(select(func.min(Usuario.created_at))).scalar()
        window = _resolve_window(
            normalized,
            datetime.utcnow(),
            earliest,
            month=month,
            year=year,
        )
        return {
            "periodo": window.key,
            "periodoLabel": window.label,
            "mesAno": window.mes_ano,
            "janelaLabel": window.janela_label,
            "bucketLabel": window.bucket_label,
            "kpis": _build_kpis(session, window),
            "crescimentoAdesao": _build_growth(session, window),
            "performanceScraper": _build_scraper_performance(session, window),
            "topProdutos": _build_top_produtos(session, window),
            "alcanceGeografico": _build_alcance(session, window),
            "telemetria": _build_telemetria(session, window),
            "logs": _build_logs(session, window),
        }
    finally:
        session.close()


def _serialize_usuario(
    usuario: Usuario, notas_count: int = 0, itens_count: int = 0, ultima_atividade: datetime | None = None
) -> dict[str, object]:
    return {
        "id": usuario.id,
        "email": usuario.email,
        "role": usuario.role,
        "created_at": usuario.created_at,
        "notas_count": notas_count,
        "itens_count": itens_count,
        "ultima_atividade": ultima_atividade,
        "status": usuario.status,
        "deletion_requested_at": usuario.deletion_requested_at,
        "deletion_scheduled_at": deletion_deadline(usuario),
    }


def list_usuarios(page: int, page_size: int, search: str | None, role: str | None) -> dict[str, object]:
    normalized_role = role.strip().upper() if role else None
    if normalized_role and normalized_role not in {item.value for item in UserRole}:
        raise ValidationError(
            code="INVALID_ROLE_FILTER",
            message="Perfil informado para filtro é inválido.",
            details={"field": "role"},
        )

    session = SessionLocal()
    try:
        base = select(Usuario)
        count_stmt = select(func.count()).select_from(Usuario)

        if search:
            termo = f"%{search.strip()}%"
            base = base.where(Usuario.email.ilike(termo))
            count_stmt = count_stmt.where(Usuario.email.ilike(termo))
        if normalized_role:
            base = base.where(Usuario.role == normalized_role)
            count_stmt = count_stmt.where(Usuario.role == normalized_role)

        total = int(session.execute(count_stmt).scalar() or 0)
        usuarios = session.execute(
            base.order_by(Usuario.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()

        data: list[dict[str, object]] = []
        for usuario in usuarios:
            notas_count = int(
                session.execute(
                    select(func.count())
                    .select_from(NotaFiscal)
                    .where(NotaFiscal.usuario_id == usuario.id)
                ).scalar()
                or 0
            )
            itens_count = int(
                session.execute(
                    select(func.count())
                    .select_from(ItemNotaFiscal)
                    .join(NotaFiscal, ItemNotaFiscal.id_nota_fiscal == NotaFiscal.id)
                    .where(NotaFiscal.usuario_id == usuario.id)
                ).scalar()
                or 0
            )
            ultima_atividade = session.execute(
                select(func.max(NotaFiscal.created_at)).where(NotaFiscal.usuario_id == usuario.id)
            ).scalar()
            data.append(_serialize_usuario(usuario, notas_count, itens_count, ultima_atividade))

        return {"data": data, "page": page, "page_size": page_size, "total": total}
    finally:
        session.close()


def update_usuario_role(target_id: int, new_role: str, actor_id: int) -> dict[str, object]:
    normalized_role = (new_role or "").strip().upper()
    if normalized_role not in {item.value for item in UserRole}:
        raise ValidationError(
            code="INVALID_ROLE",
            message="Perfil inválido. Use USER, ADMIN ou SUPER_ADMIN.",
            details={"field": "role"},
        )

    if target_id == actor_id:
        raise ConflictError(
            code="CANNOT_CHANGE_OWN_ROLE",
            message="Você não pode alterar o seu próprio perfil de acesso.",
            details={"usuario_id": str(target_id)},
        )

    session = SessionLocal()
    try:
        session.execute(update(Usuario).where(Usuario.role == UserRole.SUPER_ADMIN.value).values(id=Usuario.id))
        from src.api.services.account_service import lock_user
        usuario = session.get(Usuario, target_id)
        if usuario is not None:
            usuario = lock_user(session, target_id)
        if usuario is None:
            raise NotFoundError(
                code="USER_NOT_FOUND",
                message="Usuário não encontrado.",
                details={"usuario_id": str(target_id)},
            )

        if usuario.role == UserRole.SUPER_ADMIN.value and normalized_role != UserRole.SUPER_ADMIN.value:
            super_admins = int(
                session.execute(
                    select(func.count())
                    .select_from(Usuario)
                    .where(Usuario.role == UserRole.SUPER_ADMIN.value, Usuario.status == AccountStatus.ACTIVE.value)
                ).scalar()
                or 0
            )
            if super_admins <= 1:
                raise ConflictError(
                    code="LAST_SUPER_ADMIN",
                    message="O sistema precisa manter pelo menos um super admin.",
                    details={"usuario_id": str(target_id)},
                )

        usuario.role = normalized_role
        session.commit()
        session.refresh(usuario)
        return _serialize_usuario(usuario)
    finally:
        session.close()


def get_role_summary() -> dict[str, int]:
    session = SessionLocal()
    try:
        rows = session.execute(
            select(Usuario.role, func.count(Usuario.id)).group_by(Usuario.role)
        ).all()
        resumo = {item.value: 0 for item in UserRole}
        for role, quantidade in rows:
            resumo[role] = int(quantidade or 0)
        return resumo
    finally:
        session.close()
        

def delete_usuario_admin(target_id: int, actor_id: int) -> dict[str, object]:
    if target_id == actor_id:
        raise ConflictError(
            code="CANNOT_DELETE_SELF",
            message="Você não pode excluir a sua própria conta.",
            details={"usuario_id": str(target_id)},
        )

    session = SessionLocal()
    try:
        ator = session.get(Usuario, actor_id)
        if ator is None or ator.role != UserRole.SUPER_ADMIN.value or ator.status != AccountStatus.ACTIVE.value:
            raise ApiError(
                status_code=403,
                code="FORBIDDEN",
                message="Apenas super admins podem excluir usuários.",
                details={"usuario_id": str(actor_id)},
            )

        alvo = session.get(Usuario, target_id)
        if alvo is None:
            raise NotFoundError(
                code="USER_NOT_FOUND",
                message="Usuário não encontrado.",
                details={"usuario_id": str(target_id)},
            )

        removido = {"id": alvo.id, "email": alvo.email, "role": alvo.role}
        from src.api.services.account_service import schedule_account_deletion
        scheduled = schedule_account_deletion(session, target_id, source="ADMIN")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return {**removido, "deleted": False, "status": scheduled["status"], "scheduled_at": scheduled["scheduled_at"], "resumo_perfis": get_role_summary()}


def reactivate_usuario_admin(target_id: int) -> dict[str, object]:
    """Super admin reativa qualquer conta com exclusao agendada, antes do fim da carencia."""
    from src.api.services.account_service import reactivate_account
    with SessionLocal() as session:
        try:
            usuario = reactivate_account(session, target_id)
        except ApiError as exc:
            session.rollback()
            if exc.code == "USER_NOT_FOUND":
                raise NotFoundError(code="USER_NOT_FOUND", message="Usuário não encontrado.",
                    details={"usuario_id": str(target_id)}) from exc
            raise
        return _serialize_usuario(usuario)


def list_account_deletions(page: int, page_size: int) -> dict[str, object]:
    from src.database.models import AccountDeletionEvent
    from src.api import settings
    with SessionLocal() as session:
        active = AccountDeletionEvent.expires_at > datetime.utcnow()
        total = session.scalar(select(func.count()).select_from(AccountDeletionEvent).where(active)) or 0
        events = session.scalars(select(AccountDeletionEvent).where(active)
            .order_by(AccountDeletionEvent.occurred_on.desc(), AccountDeletionEvent.id)
            .offset((page - 1) * page_size).limit(page_size))
        return {"data": [{"id": e.id, "occurred_on": e.occurred_on, "source": e.source, "status": "ERASED"} for e in events],
            "total": total, "page": page, "page_size": page_size,
            "retention_days": settings.ACCOUNT_DELETION_AUDIT_DAYS}
