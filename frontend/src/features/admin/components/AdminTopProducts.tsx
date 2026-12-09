import { useState, type ReactElement } from 'react';
import { ArrowUpIcon as ArrowUp, ArrowDownIcon as ArrowDown, MinusIcon as Minus } from '@phosphor-icons/react';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../../../components/ui/table';
import { Card } from '../../../components/ui/card';
import type { TopProduto } from '../types';
import { MetricHead } from './MetricHead';

const TOOLTIP =
  'Produtos mais comprados pelos usuários no período e seus respectivos preços médios na Bahia.';

interface AdminTopProductsProps {
  produtos: TopProduto[];
  bucketLabel?: string;
}

const formatBRL = (value: number) =>
  new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(value);

const IconUp = <ArrowUp size={14} aria-hidden="true" />;
const IconDown = <ArrowDown size={14} aria-hidden="true" />;
const IconNeutral = <Minus size={14} aria-hidden="true" />;

const variationVisual = (variacao: number): { className: string; icon: ReactElement } => {
  if (variacao > 0) return { className: 'text-primary', icon: IconUp };
  if (variacao < 0) return { className: 'text-red-300', icon: IconDown };
  return { className: 'text-muted-foreground', icon: IconNeutral };
};

export function AdminTopProducts({ produtos, bucketLabel = 'Período' }: AdminTopProductsProps) {
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const selectedProduct = produtos.find((p) => p.nome === selectedName) ?? produtos[0] ?? null;
  const historico = selectedProduct?.historico ?? [];

  return (
    <Card className="min-w-0 gap-4 px-4">
      <MetricHead title="Top Produtos na Bahia" tooltip={TOOLTIP} />

      <div className="space-y-2">
        <div className="m-0 text-xs text-muted-foreground">
          Variação do preço médio em relação ao período anterior (clique em um produto para ver a evolução)
        </div>
        <div className="flex flex-wrap gap-4">
          <span className="inline-flex items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center justify-end gap-1 whitespace-nowrap text-primary">{IconUp}</span>
            Subiu
          </span>
          <span className="inline-flex items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center justify-end gap-1 whitespace-nowrap text-red-300">{IconDown}</span>
            Caiu
          </span>
          <span className="inline-flex items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center justify-end gap-1 whitespace-nowrap text-muted-foreground">{IconNeutral}</span>
            Estável / sem base
          </span>
        </div>
      </div>

      <div className="min-w-0 overflow-x-auto">
        <Table aria-label="Produtos mais comprados">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Produto</TableHead>
              <TableHead scope="col" className="text-right tabular-nums">Compras</TableHead>
              <TableHead scope="col" className="text-right tabular-nums">Preço Médio</TableHead>
              <TableHead scope="col" className="text-right tabular-nums">Variação</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {produtos.length === 0 ? (
              <TableRow>
                <TableCell colSpan={4} className="py-8 text-center text-muted-foreground">
                  Nenhum item catalogado no período selecionado.
                </TableCell>
              </TableRow>
            ) : (
              produtos.map((produto) => {
                const variation = variationVisual(produto.variacaoPercentual);
                const absVariation = `${Math.abs(produto.variacaoPercentual).toFixed(1)}%`;
                const isSelected = selectedProduct?.nome === produto.nome;
                return (
                  <TableRow
                    key={produto.nome}
                    onClick={() => setSelectedName(produto.nome)}
                    className={`cursor-pointer transition-colors ${isSelected ? 'bg-muted/70' : 'hover:bg-muted/50'}`}
                    aria-selected={isSelected}
                  >
                    <TableCell className={isSelected ? 'font-medium text-primary' : undefined}>
                      {produto.nome}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{produto.ocorrencias}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatBRL(produto.precoMedio)}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      <span className={`inline-flex items-center justify-end gap-1 whitespace-nowrap ${variation.className}`}>
                        {variation.icon}
                        {absVariation}
                      </span>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      {selectedProduct && (
        <div className="space-y-2 border-t border-border pt-4">
          <div className="text-xs font-medium text-muted-foreground">
            Evolução do preço médio — <span className="text-foreground">{selectedProduct.nome}</span>
          </div>
          {historico.length === 0 ? (
            <div className="flex h-44 items-center justify-center text-center text-sm text-muted-foreground">
              Sem histórico de preços suficiente no período.
            </div>
          ) : (
            <div style={{ width: '100%', height: '190px' }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={historico} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="periodo"
                    stroke="var(--muted-foreground)"
                    fontSize={11}
                    tickLine={false}
                    axisLine={false}
                    padding={{ left: 16, right: 16 }}
                  />
                  <YAxis
                    stroke="var(--muted-foreground)"
                    fontSize={11}
                    tickLine={false}
                    axisLine={false}
                    width={78}
                    domain={[
                      (min: number) => Math.max(0, Number((min * 0.9).toFixed(2))),
                      (max: number) => Number(((max || 1) * 1.1).toFixed(2)),
                    ]}
                    tickFormatter={formatBRL}
                  />
                  <Tooltip
                    contentStyle={{
                      background: 'var(--popover)',
                      border: '1px solid var(--border)',
                      borderRadius: 'var(--radius)',
                      color: 'var(--popover-foreground)',
                    }}
                    itemStyle={{ color: 'var(--popover-foreground)' }}
                    formatter={(value) => [formatBRL(Number(value ?? 0)), 'Preço médio']}
                    labelFormatter={(label) => `${bucketLabel}: ${label}`}
                  />
                  <Line
                    type="monotone"
                    dataKey="precoMedio"
                    stroke="#17c85f"
                    strokeWidth={2.5}
                    dot={{ r: 3.5, fill: '#17c85f', stroke: 'var(--card)', strokeWidth: 1.5 }}
                    activeDot={{ r: 5, fill: '#17c85f' }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}