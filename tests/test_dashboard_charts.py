import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.services import admin_service, dashboard_service
from src.database.models import Base, Estabelecimento, ItemNotaFiscal, NotaFiscal, Produto, Usuario


class DashboardChartsTests(unittest.TestCase):

    def setUp(self):
        self.engine = create_engine('sqlite://', poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.patches = [
            patch.object(dashboard_service, 'SessionLocal', self.sessions),
            patch.object(admin_service, 'SessionLocal', self.sessions),
        ]
        for item in self.patches:
            item.start()

        with self.sessions() as session:
            session.add(Usuario(id=1, email='user@example.com', password_hash='hash', role='USER'))
            session.add(Estabelecimento(id=1, nome_fantasia='Loja', razao_social='Loja', cnpj='1', logradouro='Rua', cidade='Salvador', estado='BA'))
            session.add_all([
                Produto(id=1, descricao='Cerveja', categoria='Outros', codigo_NCM_comercial='22030000'),
                Produto(id=2, descricao='Detergente', categoria='Outros', codigo_NCM_comercial='34022000'),
            ])
            session.commit()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.engine.dispose()

    def _nota(self, session, nota_id, comprado_em, itens, meio=None):
        nota = NotaFiscal(
            id=nota_id, usuario_id=1, estabelecimento_id=1, codigo_acesso=str(nota_id) * 44,
            data_compra=comprado_em, created_at=comprado_em, meio_pagamento=meio,
            valor_total_nota=sum(preco for _, preco in itens),
        )
        for produto_id, preco in itens:
            nota.itens.append(ItemNotaFiscal(id_produto=produto_id, quantidade=1, valor_unitario=preco))
        session.add(nota)

    def test_produtos_frequentes_trazem_categoria_e_historico_de_meses_anteriores(self):
        with self.sessions() as session:
            self._nota(session, 1, datetime(2026, 10, 5, 10), [(1, 5.0), (2, 3.0)])
            self._nota(session, 2, datetime(2026, 11, 3, 9), [(1, 6.0)])
            self._nota(session, 3, datetime(2026, 11, 3, 18), [(1, 7.0)])
            session.commit()

        novembro = dashboard_service.get_dashboard_data(1)[0]
        self.assertEqual('Novembro 2026', novembro['mesAno'])
        cerveja = novembro['produtosFrequentes'][0]
        self.assertEqual('Bebidas', cerveja['categoria'])
        self.assertEqual(2, cerveja['ocorrencias'])
        # Outubro entra no histórico; as duas compras de 03/11 viram um ponto.
        self.assertEqual(
            [{'data': '05/10/26', 'preco': 5.0}, {'data': '03/11/26', 'preco': 6.5}],
            cerveja['historico'],
        )

        outubro = dashboard_service.get_dashboard_data(1)[1]
        categorias = {produto['categoria'] for produto in outubro['produtosFrequentes']}
        self.assertEqual({'Bebidas', 'Limpeza'}, categorias)
        cerveja_outubro = next(p for p in outubro['produtosFrequentes'] if p['nome'] == 'Cerveja')
        self.assertEqual([{'data': '05/10/26', 'preco': 5.0}], cerveja_outubro['historico'])

    def test_formas_de_pagamento_distinguem_os_tipos(self):
        casos = {
            '17 - PIX Dinâmico': 'Pix',
            '03 - Cartão de Crédito': 'Cartão de Crédito',
            '04 - Cartão de Débito': 'Cartão de Débito',
            '05 - Crédito em Loja': 'Crédito em Loja',
            '15 - Boleto Bancário': 'Boleto Bancário',
            '18 - Transferência Bancária / Carteira Digital': 'Transferência / Carteira Digital',
            '11 - Vale Refeição': 'Vale Refeição',
            '99 - Outros': 'Outros',
            'Cartão de Débito': 'Cartão de Débito',
            'Credito loja': 'Crédito em Loja',
            '01': 'Dinheiro',
            None: 'Não informado',
        }
        for valor, esperado in casos.items():
            self.assertEqual(esperado, admin_service._normalize_meio_pagamento(valor), valor)
        for label in set(casos.values()):
            self.assertIn(label, admin_service.PAYMENT_COLORS)

    def test_top_produtos_traz_historico_por_bucket(self):
        agora = datetime.utcnow()
        with self.sessions() as session:
            self._nota(session, 1, agora - timedelta(days=20), [(1, 5.0)], meio='04 - Cartão de Débito')
            self._nota(session, 2, agora - timedelta(hours=1), [(1, 7.0), (2, 3.0)], meio='17 - PIX Dinâmico')
            session.commit()

        dados = admin_service.get_admin_dashboard('30d')
        cerveja = next(p for p in dados['topProdutos'] if p['nome'] == 'Cerveja')
        self.assertEqual([5.0, 7.0], [ponto['precoMedio'] for ponto in cerveja['historico']])
        self.assertTrue(all(ponto['periodo'].startswith('Semana') for ponto in cerveja['historico']))

        meios = {fatia['label'] for fatia in dados['telemetria']['meiosPagamento']}
        self.assertEqual({'Cartão de Débito', 'Pix'}, meios)


if __name__ == '__main__':
    unittest.main()
