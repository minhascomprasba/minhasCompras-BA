import { useState, useEffect } from 'react';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts';
import type { ProdutoFrequente } from '../types';
import {
  Combobox,
  ComboboxTrigger,
  ComboboxValue,
  ComboboxInput,
  ComboboxContent,
  ComboboxList,
  ComboboxItem,
  ComboboxEmpty,
} from '@/components/ui/combobox';
import { Label } from '@/components/ui/label';
import { formatCurrency } from '../format';

interface PriceEvolutionChartProps {
  data: ProdutoFrequente[];
  onProductSelect?: (productName: string) => void;
  emptyMessage?: string;
}

export function PriceEvolutionChart({
  data,
  onProductSelect,
  emptyMessage = 'Nenhum produto frequente encontrado.',
}: PriceEvolutionChartProps) {
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const activeProduct = data.find((product) => product.nome === selectedName) ?? data[0] ?? null;

  useEffect(() => {
    onProductSelect?.(activeProduct?.nome ?? '');
  }, [activeProduct, onProductSelect]);

  if (data.length === 0) {
    return (
      <div className="flex min-h-64 items-center justify-center text-center text-sm text-muted-foreground">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="dashboard-product">Pesquisar produto</Label>
        <Combobox
          items={data}
          value={activeProduct}
          onValueChange={(next) => {
            if (next) setSelectedName(next.nome);
          }}
          itemToStringLabel={(product) => product.nome}
          isItemEqualToValue={(a, b) => a.nome === b.nome}
        >
          <ComboboxTrigger id="dashboard-product" aria-label="Selecionar produto">
            <ComboboxValue placeholder="Selecionar produto..." />
          </ComboboxTrigger>
          <ComboboxContent className="p-1.5">
            <div className="pb-1.5">
              <ComboboxInput placeholder="Pesquisar produto..." aria-label="Pesquisar produto" />
            </div>
            <ComboboxEmpty>Nenhum produto encontrado.</ComboboxEmpty>
            <ComboboxList>
              {(product: ProdutoFrequente, index: number) => (
                <ComboboxItem key={`${product.nome}-${index}`} value={product}>
                  {product.nome}
                </ComboboxItem>
              )}
            </ComboboxList>
          </ComboboxContent>
        </Combobox>
      </div>

      {/* Gráfico de Linha */}
      <div className="h-64 w-full min-w-0">
        {activeProduct && activeProduct.historico && activeProduct.historico.length > 0 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              accessibilityLayer
              data={activeProduct.historico}
              margin={{ top: 10, right: 16, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="data"
                stroke="var(--muted-foreground)"
                fontSize={11}
                tickLine={false}
                axisLine={false}
                padding={{ left: 20, right: 20 }}
              />
              <YAxis
                stroke="var(--muted-foreground)"
                fontSize={11}
                tickLine={false}
                axisLine={false}
                domain={[
                  (min: number) => Math.max(0, Number((min * 0.9).toFixed(2))),
                  (max: number) => Number(((max || 1) * 1.1).toFixed(2)),
                ]}
                width={85}
                tickFormatter={formatCurrency}
              />
              <Tooltip
                contentStyle={{
                  background: 'var(--popover)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                  color: 'var(--popover-foreground)',
                }}
                itemStyle={{ color: 'var(--popover-foreground)' }}
                formatter={(value) => [formatCurrency(Number(value ?? 0)), 'Preço']}
                labelFormatter={(label) => `Data: ${label}`}
              />
              <Line
                type="monotone"
                dataKey="preco"
                stroke="var(--primary)"
                strokeWidth={3}
                dot={{ r: 4, stroke: 'var(--primary)', strokeWidth: 1, fill: 'var(--card)' }}
                activeDot={{ r: 6, stroke: 'var(--primary)', strokeWidth: 2, fill: 'var(--primary)' }}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
            Nenhum histórico de preço para este produto.
          </div>
        )}
      </div>

      {activeProduct && activeProduct.historico.length === 1 && (
        <p className="m-0 text-xs text-muted-foreground">
          Apenas um registro de compra encontrado; novas compras em outros meses formarão a linha de evolução.
        </p>
      )}
    </div>
  );
}