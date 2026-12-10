import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';
import { useEffect, useState } from 'react';
import { useAuth } from '../../features/auth/AuthContext';
import { useDashboard } from '../../features/dashboard/hooks/useDashboard';
import { CategoryDonutChart } from '../../features/dashboard/components/CategoryDonutChart';
import { PriceEvolutionChart } from '../../features/dashboard/components/PriceEvolutionChart';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardAction, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Alert } from '@/components/ui/alert';
import { CaretLeftIcon as ChevronLeft, CaretRightIcon as ChevronRight, WarningCircleIcon as CircleAlert, CircleNotchIcon as LoaderCircle, XIcon as X } from '@phosphor-icons/react';
import { DashboardMetrics } from '@/features/dashboard/components/DashboardMetrics';
import { formatCurrency } from '@/features/dashboard/format';
import type { DashboardData, ProdutoFrequente } from '@/features/dashboard/types';

/** Une produtos de todos os meses para o gráfico de evolução (histórico completo). */
function mergeProductsAcrossMonths(months: DashboardData[]): ProdutoFrequente[] {
  const byName = new Map<string, ProdutoFrequente>();
  for (const month of months) {
    for (const product of month.produtosFrequentes) {
      const previous = byName.get(product.nome);
      if (!previous) {
        byName.set(product.nome, { ...product });
        continue;
      }
      const historico =
        product.historico.length > previous.historico.length ? product.historico : previous.historico;
      byName.set(product.nome, {
        ...previous,
        ocorrencias: (previous.ocorrencias ?? 0) + (product.ocorrencias ?? 0),
        historico,
        sem_gtin: Boolean(previous.sem_gtin) || Boolean(product.sem_gtin),
      });
    }
  }
  return Array.from(byName.values()).sort(
    (a, b) => (b.ocorrencias ?? 0) - (a.ocorrencias ?? 0) || a.nome.localeCompare(b.nome)
  );
}

const MONTHS_PT = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
];

function currentMesAno(): string {
  const now = new Date();
  return `${MONTHS_PT[now.getMonth()]} ${now.getFullYear()}`;
}

export function DashboardPage() {
  const { user } = useAuth();
  const { data: dashboardData, isLoading, isError } = useDashboard(user?.id || null);

  const [monthIndex, setMonthIndex] = useState(0);
  const [monthInitialized, setMonthInitialized] = useState(false);
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [selectedProductName, setSelectedProductName] = useState('');

  useEffect(() => {
    if (!dashboardData?.length || monthInitialized) return;
    const idx = dashboardData.findIndex((entry) => entry.mesAno === currentMesAno());
    if (idx >= 0) setMonthIndex(idx);
    setMonthInitialized(true);
  }, [dashboardData, monthInitialized]);

  if (isLoading) {
    return (
      <div className="page-layout page-state" role="status">
        <div className="flex flex-col items-center gap-3 text-muted-foreground">
          <LoaderCircle className="size-10 animate-spin" aria-hidden="true" />
          <span className="text-muted-foreground">Carregando dados do painel...</span>
        </div>
      </div>
    );
  }

  if (isError || !dashboardData) {
    return (
      <div data-scope="dashboard" className="page-layout page-state">
        <Alert variant="destructive" className="max-w-md text-center">
          <CircleAlert className="size-5 shrink-0" aria-hidden="true" />
          <h2>Erro ao carregar dados</h2>
          <p>
            Ocorreu um erro ao carregar as informações do dashboard. Por favor, tente novamente mais tarde.
          </p>
        </Alert>
      </div>
    );
  }

  // Se o monthIndex for maior ou igual ao tamanho do array (por segurança), fixa no último
  const activeMonthIndex = monthIndex >= dashboardData.length ? dashboardData.length - 1 : monthIndex;
  const currentData = dashboardData[activeMonthIndex];

  const activeCategory =
    selectedCategory &&
    currentData.gastosPorCategoria.some((item) => item.categoria === selectedCategory)
      ? selectedCategory
      : null;

  // Evolução de preço: todos os produtos do usuário (não só do mês selecionado).
  const allTimeProducts = mergeProductsAcrossMonths(dashboardData);
  const filteredProducts = activeCategory
    ? allTimeProducts.filter((produto) => (produto.categoria ?? 'Outros') === activeCategory)
    : allTimeProducts;

  const filteredSemGtin =
    activeCategory && currentData.gruposNcmSemGtin
      ? currentData.gruposNcmSemGtin.filter((grupo) => grupo.categoria === activeCategory)
      : currentData.gruposNcmSemGtin ?? [];

  const handlePrevMonth = () => {
    if (activeMonthIndex < dashboardData.length - 1) {
      setMonthIndex(activeMonthIndex + 1);
      setSelectedCategory(null);
    }
  };

  const handleNextMonth = () => {
    if (activeMonthIndex > 0) {
      setMonthIndex(activeMonthIndex - 1);
      setSelectedCategory(null);
    }
  };

  return (
    <div data-scope="dashboard" className="page-layout">
      {/* Header com Seletor de Período */}
      <div className="page-header">
        <div className="page-heading">
          <h1 className="page-title">Painel de Controle</h1>
          <p className="page-description">Visão geral de seus hábitos e comportamento de gastos</p>
        </div>

        <div className="flex items-center gap-2 rounded-lg border border-border bg-card p-1">
          <Button
            onClick={handlePrevMonth}
            variant="ghost" size="icon"
            disabled={activeMonthIndex === dashboardData.length - 1}
            aria-label="Mês anterior"
          >
            <ChevronLeft className="size-5 shrink-0" aria-hidden="true" />
          </Button>
          <span className="min-w-32 text-center text-sm font-medium">{currentData.mesAno}</span>
          <Button
            onClick={handleNextMonth}
            variant="ghost" size="icon"
            disabled={activeMonthIndex === 0}
            aria-label="Próximo mês"
          >
            <ChevronRight className="size-5 shrink-0" aria-hidden="true" />
          </Button>
        </div>
      </div>

      <DashboardMetrics data={currentData} />

      {/* Grid de Gráficos */}
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {/* Gráfico de Rosca */}
        <Card className="min-w-0 overflow-visible">
          <CardHeader>
            <CardTitle>Distribuição de Gastos</CardTitle>
            <CardDescription>
              {activeCategory
                ? `Filtrando por: ${activeCategory}`
                : 'Clique em uma categoria para filtrar os painéis'}
            </CardDescription>
            {activeCategory && (
              <CardAction>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setSelectedCategory(null)}
                >
                  <X className="size-3.5" aria-hidden="true" />
                  Limpar filtro
                </Button>
              </CardAction>
            )}
          </CardHeader>
          <CardContent className="min-w-0">
            <CategoryDonutChart
              data={currentData.gastosPorCategoria}
              selectedCategory={activeCategory}
              onCategorySelect={setSelectedCategory}
            />
          </CardContent>
        </Card>

        {/* Gráfico de Evolução de Preço */}
        <Card className="min-w-0 overflow-visible">
          <CardHeader>
            <CardTitle>Evolução de Preço por Produto</CardTitle>
            {(selectedProductName || activeCategory) && (
              <CardDescription>
                {activeCategory ? `Categoria: ${activeCategory}` : ''}
                {activeCategory && selectedProductName ? ' · ' : ''}
                {selectedProductName ? `Produto: ${selectedProductName}` : ''}
              </CardDescription>
            )}
            {activeCategory && (
              <CardAction>
                <Badge variant="secondary">{activeCategory}</Badge>
              </CardAction>
            )}
          </CardHeader>
          <CardContent className="min-h-64 min-w-0">
            <PriceEvolutionChart
              key={`${activeCategory ?? 'all'}`}
              data={filteredProducts}
              onProductSelect={setSelectedProductName}
              emptyMessage={
                activeCategory
                  ? `Nenhum produto encontrado na categoria ${activeCategory}.`
                  : 'Nenhum produto comprado ainda.'
              }
            />
          </CardContent>
        </Card>
      </div>

      {currentData.gruposNcmSemGtin && currentData.gruposNcmSemGtin.length > 0 && (
        <Card className="min-w-0 overflow-visible">
          <CardHeader>
            <CardTitle>Produtos sem GTIN agrupados por NCM</CardTitle>
            <CardDescription>
              {activeCategory
                ? `Itens identificados com EAN "SEM GTIN" na categoria ${activeCategory}`
                : 'Itens identificados com EAN "SEM GTIN", agrupados pelo código NCM'}
            </CardDescription>
            {activeCategory && (
              <CardAction>
                <Badge variant="secondary">{activeCategory}</Badge>
              </CardAction>
            )}
          </CardHeader>
          {filteredSemGtin.length === 0 ? (
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              Nenhum produto sem GTIN encontrado na categoria {activeCategory}.
            </CardContent>
          ) : (
            <div className="overflow-x-auto px-4">
              <Table className="w-full text-sm">
                <TableHeader>
                  <TableRow>
                    <TableHead>Descrição / NCM</TableHead>
                    <TableHead>Categoria</TableHead>
                    <TableHead className="text-center">Produtos</TableHead>
                    <TableHead className="text-right">Total (R$)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredSemGtin.map((grupo) => (
                    <TableRow key={grupo.ncm}>
                      <TableCell>
                        <div className="mb-0.5 font-medium">
                          {grupo.produto_nome || 'Produto sem nome'}
                        </div>
                        <div className="font-mono text-xs text-muted-foreground">
                          NCM: {grupo.ncm}
                        </div>
                      </TableCell>
                      <TableCell>{grupo.categoria}</TableCell>
                      <TableCell className="text-center">{grupo.quantidade_produtos}</TableCell>
                      <TableCell className="text-right font-semibold tabular-nums">
                        {formatCurrency(grupo.valor_total)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}