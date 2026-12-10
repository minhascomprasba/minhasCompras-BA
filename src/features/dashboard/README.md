# Feature: dashboard

Agregações de gastos do usuário: KPIs mensais, distribuição por categoria (donut interativo) e evolução de preços de produtos frequentes (linha). Renderizado em `DashboardPage`.

## Estrutura

```
dashboard/
├── components/
│   ├── CategoryDonutChart.tsx   # Gráfico de rosca de gastos por categoria com filtro por clique
│   ├── DashboardMetrics.tsx     # Cards de KPIs mensais do usuário
│   └── PriceEvolutionChart.tsx  # Gráfico de linha de histórico de preços com combobox pesquisável
├── hooks/
│   └── useDashboard.ts          # Hook React Query dos dados agregados
├── services/
│   └── dashboardService.ts      # GET /dashboard via apiClient
├── types.ts                     # DTOs da API e tipos derivados
├── mockDashboardData.ts         # Fixture `mockDashboardData: DashboardData[]` para desenvolvimento/preview
├── format.ts                    # Utilitário de formatação de moeda (BRL)
└── README.md
```

## API pública

### Hook — `hooks/useDashboard.ts`

```ts
function useDashboard(userId: number | null): UseQueryResult<DashboardData[], AppError>;
// queryKey: ['dashboard', userId] — cache delimitado por sessão.
// enabled: !!userId — não dispara antes da auth resolver.
```

`DashboardPage` consome a lista retornada (um item por mês, ex.: `"Junho 2026"`) para montar os KPIs e alimentar os gráficos.

### Serviço — `services/dashboardService.ts`

```ts
const dashboardService = {
  getDashboard(): Promise<DashboardData[]>; // GET /dashboard
};
```

### Tipos — `types.ts`

```ts
interface GastoPorCategoria { categoria: string; valor: number; percentual: number }
interface HistoricoPreco    { data: string; preco: number }        // data em DD/MM/AA ou YYYY-MM-DD
interface ProdutoFrequente  {
  nome: string;
  categoria?: string;
  ocorrencias?: number;
  historico: HistoricoPreco[];
  codigo_NCM_comercial?: string | null;
  sem_gtin?: boolean;
}
interface GrupoNcmSemGtin   {
  ncm: string;
  categoria: string;
  quantidade_produtos: number;
  valor_total: number;
  produto_nome?: string;
}
interface DashboardData     {
  mesAno: string;                    // ex.: "Junho 2026"
  mediaGastosMensal: number;
  quantidadeNotas: number;
  ticketMedio: number;
  gastosPorCategoria: GastoPorCategoria[];
  produtosFrequentes: ProdutoFrequente[];
  gruposNcmSemGtin?: GrupoNcmSemGtin[];
}
```

## Componentes

```tsx
function CategoryDonutChart({
  data,
  selectedCategory,
  onCategorySelect,
}: {
  data: GastoPorCategoria[];
  selectedCategory?: string | null;
  onCategorySelect?: (category: string | null) => void;
}): JSX.Element;
// Rosca Recharts (Pie com innerRadius) com total central.
// Permite seleção interativa da categoria tanto pelo clique na fatia quanto na legenda.
// Aplica opacidade reduzida nas fatias não selecionadas e borda de destaque na ativa.
// Cores fixas mapeadas por categoria (CATEGORY_COLORS, cobrindo Mercado, Bebidas, Limpeza, etc.).

function PriceEvolutionChart({
  data,
  onProductSelect,
  emptyMessage,
}: {
  data: ProdutoFrequente[];
  onProductSelect?: (productName: string) => void;
  emptyMessage?: string;
}): JSX.Element;
// Linha Recharts do histórico de preço do produto selecionado.
// Seleção interna via Combobox com busca em popup (Base UI), comparando itens por nome.
// Ajuste automático de eixos com folga percentual para pontos únicos ou preços estáveis.
// Elevação de callback: reporta o produto escolhido ao pai (DashboardPage exibe no card).
```

## Notas

- Erros chegam tipados como `AppError` (ver `src/shared/api/errors.ts`).
- Ao alternar o mês no `DashboardPage`, qualquer categoria filtrada é automaticamente redefinida.
- A categoria selecionada no donut também filtra a listagem de produtos frequentes e a tabela de itens sem GTIN agrupados por NCM.