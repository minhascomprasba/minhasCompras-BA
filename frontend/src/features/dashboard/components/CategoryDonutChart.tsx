import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip } from 'recharts';
import type { GastoPorCategoria } from '../types';
import { formatCurrency } from '../format';

interface CategoryDonutChartProps {
  data: GastoPorCategoria[];
  selectedCategory?: string | null;
  onCategorySelect?: (category: string | null) => void;
}

const CATEGORY_COLORS: Record<string, string> = {
  'Mercado': 'var(--primary)',
  'Bebidas': 'var(--brand-blue-light)',
  'Limpeza': '#14b8a6',
  'Alimentação': '#22d3ee',
  'Combustível': 'var(--warning)',
  'Farmácia': '#ec4899',
  'Vestuário': '#8b5cf6',
  'Outros': 'var(--muted-foreground)',
};

const DEFAULT_COLOR = 'var(--muted-foreground)';

export function CategoryDonutChart({
  data,
  selectedCategory = null,
  onCategorySelect,
}: CategoryDonutChartProps) {
  // Calcular total para exibir no centro do gráfico
  const total = data.reduce((acc, curr) => acc + curr.valor, 0);

  if (total === 0) {
    return (
      <div className="flex min-h-64 items-center justify-center text-sm text-muted-foreground">
        Nenhum gasto por categoria neste mês.
      </div>
    );
  }

  const toggleCategory = (categoria?: string) => {
    if (!categoria || !onCategorySelect) return;
    onCategorySelect(selectedCategory === categoria ? null : categoria);
  };

  return (
    <div data-scope="category-donut" className="flex min-h-64 w-full flex-col items-center gap-4 sm:flex-row">
      {/* Container do Gráfico */}
      <div className="relative h-56 w-48 shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart accessibilityLayer>
            <Pie
              data={data}
              cx="50%"
              cy="50%"
              innerRadius={60}
              outerRadius={85}
              paddingAngle={3}
              dataKey="valor"
              nameKey="categoria"
              className={onCategorySelect ? 'cursor-pointer outline-none' : 'outline-none'}
              onClick={(_, index) => toggleCategory(data[index]?.categoria)}
            >
              {data.map((entry, index) => {
                const isSelected = selectedCategory === entry.categoria;
                const isDimmed = selectedCategory !== null && !isSelected;

                return (
                  <Cell
                    key={`cell-${index}`}
                    fill={CATEGORY_COLORS[entry.categoria] || DEFAULT_COLOR}
                    fillOpacity={isDimmed ? 0.3 : 1}
                    stroke={isSelected ? 'var(--foreground)' : 'var(--card)'}
                    strokeWidth={isSelected ? 3 : 2}
                  />
                );
              })}
            </Pie>
            <Tooltip
              contentStyle={{
                background: 'var(--popover)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius)',
                color: 'var(--popover-foreground)',
              }}
              itemStyle={{ color: 'var(--popover-foreground)' }}
              formatter={(value, name) => [formatCurrency(Number(value ?? 0)), name]}
              wrapperStyle={{ zIndex: 10 }}
            />
          </PieChart>
        </ResponsiveContainer>

        {/* Label Central */}
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-xs text-muted-foreground">
            Total Gasto
          </span>
          <span className="text-sm font-semibold tabular-nums">
            {formatCurrency(total)}
          </span>
        </div>
      </div>

      {/* Legenda Customizada */}
      <div className="flex w-full min-w-0 flex-col gap-1.5">
        {data.map((item) => {
          const isSelected = selectedCategory === item.categoria;
          const isDimmed = selectedCategory !== null && !isSelected;

          return (
            <button
              key={item.categoria}
              type="button"
              aria-pressed={isSelected}
              onClick={() => toggleCategory(item.categoria)}
              className={`flex w-full flex-wrap items-center justify-between gap-2 rounded-md border px-2 py-1.5 text-left font-sans text-sm text-foreground transition-colors focus-visible:outline-2 focus-visible:outline-ring ${
                onCategorySelect ? 'cursor-pointer' : 'cursor-default'
              } ${
                isSelected
                  ? 'border-primary/50 bg-muted'
                  : 'border-transparent bg-transparent hover:bg-muted/60'
              } ${isDimmed ? 'opacity-50' : ''}`}
            >
              <span className="flex items-center gap-2">
                <span
                  className="inline-block size-2.5 shrink-0 rounded-sm"
                  style={{ backgroundColor: CATEGORY_COLORS[item.categoria] || DEFAULT_COLOR }}
                />
                <span>{item.categoria}</span>
              </span>
              <span className="font-medium tabular-nums">
                <span>{formatCurrency(item.valor)}</span>
                <span className="ml-2 text-xs font-normal text-muted-foreground">{item.percentual}%</span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}