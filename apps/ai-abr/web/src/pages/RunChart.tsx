import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { useTranslation } from "react-i18next";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";

export function RunChart({ rows }: { rows: Array<{ status: string }> }) {
  const { t } = useTranslation();
  const config = {
    count: { label: t("runs.chart"), color: "var(--chart-4)" },
  } satisfies ChartConfig;
  const data = Object.entries(
    rows.reduce<Record<string, number>>((acc, row) => {
      acc[row.status] = (acc[row.status] || 0) + 1;
      return acc;
    }, {}),
  ).map(([status, count]) => ({ status, count }));
  if (!data.length) return null;
  return (
    <ChartContainer config={config} className="mt-4 h-40 w-full rounded-lg bg-card p-3">
      <BarChart data={data}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="status" tickLine={false} axisLine={false} />
        <YAxis allowDecimals={false} width={24} />
        <ChartTooltip content={<ChartTooltipContent />} />
        <Bar dataKey="count" fill="var(--color-count)" radius={4} />
      </BarChart>
    </ChartContainer>
  );
}
