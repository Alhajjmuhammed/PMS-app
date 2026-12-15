import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, RefreshControl } from 'react-native';
import { Text, Card, DataTable } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { reportsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { addLocalDays, displayDate, toLocalDateString } from '../../utils/dates';
import { usePermissions } from '../../hooks/usePermissions';
import { moneyOrDash, numberOrDash } from '../../utils/format';
import { C } from '../../theme';
import { FilterChips } from '../../components/FilterChips';
import { t } from '../../i18n';

export default function ReportsScreen() {
  const { canDo } = usePermissions();
  // Revenue figures need reports.financial (server: /reports/revenue/)
  const financial = canDo('reports.revenue');
  const [chosenView, setView] = useState('daily');
  // The revenue view needs reports.financial; it may be taken away while open
  const view = chosenView === 'revenue' && !financial ? 'daily' : chosenView;
  const [refreshing, setRefreshing] = useState(false);
  const today = toLocalDateString(); // local day, not UTC
  // Occupancy / revenue reports cover the last 30 days (backend params: start, end)
  const monthAgo = addLocalDays(-29);
  const range = { start: monthAgo, end: today };

  const { data: dailyStats, isLoading: loadingDaily, error: errorDaily, refetch: refetchDaily } = useQuery({
    queryKey: ['dailyStats', today],
    queryFn: () => reportsApi.dailyStats(today),
    enabled: view === 'daily',
  });

  const { data: occupancy, isLoading: loadingOccupancy, error: errorOccupancy, refetch: refetchOccupancy } = useQuery({
    queryKey: ['occupancyReport', range.start, range.end],
    queryFn: () => reportsApi.occupancy(range),
    // Revenue view also uses the ADR / RevPAR averages from this report
    enabled: view === 'occupancy' || view === 'revenue',
  });

  const { data: revenue, isLoading: loadingRevenue, error: errorRevenue, refetch: refetchRevenue } = useQuery({
    queryKey: ['revenueReport', range.start, range.end],
    queryFn: () => reportsApi.revenue(range),
    enabled: view === 'revenue' && financial,
  });

  const onRefresh = async () => {
    setRefreshing(true);
    if (view === 'daily') await refetchDaily();
    if (view === 'occupancy') await refetchOccupancy();
    if (view === 'revenue') await Promise.all([refetchRevenue(), refetchOccupancy()]);
    setRefreshing(false);
  };

  const isLoading = loadingDaily || loadingOccupancy || loadingRevenue;
  const error =
    (view === 'daily' && errorDaily) ||
    (view === 'occupancy' && errorOccupancy) ||
    (view === 'revenue' && errorRevenue);

  if (isLoading) return <Loading message={t('Loading reports...')} />;

  // Revenue / ADR / RevPAR come back null without reports.financial: never "0.00".
  const money = moneyOrDash;

  const renderDailyStats = () => {
    const stats = dailyStats?.data;
    if (!stats) return null;

    return (
      <View>
        <Card style={styles.card}>
          <Card.Title title={t('Occupancy Statistics')} />
          <Card.Content>
            <View style={styles.statRow}>
              <View style={styles.stat}>
                <Text variant="headlineMedium">{Number(stats.rooms_sold ?? 0)}</Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Occupied Rooms')}</Text>
              </View>
              <View style={styles.stat}>
                <Text variant="headlineMedium">
                  {Math.max(Number(stats.total_rooms ?? 0) - Number(stats.rooms_sold ?? 0), 0)}
                </Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Available Rooms')}</Text>
              </View>
              <View style={styles.stat}>
                <Text variant="headlineMedium">{numberOrDash(stats.occupancy_percent, 1, '%')}</Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Occupancy Rate')}</Text>
              </View>
            </View>
          </Card.Content>
        </Card>

        {financial && <Card style={styles.card}>
          <Card.Title title={t('Revenue Statistics')} />
          <Card.Content>
            <View style={styles.statRow}>
              <View style={styles.stat}>
                <Text variant="titleLarge" style={styles.revenue}>
                  {money(stats.room_revenue, 0)}
                </Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Room Revenue')}</Text>
              </View>
              <View style={styles.stat}>
                <Text variant="titleLarge" style={styles.revenue}>
                  {money(stats.total_revenue, 0)}
                </Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Total Revenue')}</Text>
              </View>
            </View>

            {stats.restaurant_charged != null && (
              <View style={styles.row}>
                <Text variant="bodyMedium" style={styles.rowName}>{t('Restaurant, charged to room')}</Text>
                <Text variant="titleMedium">{money(stats.restaurant_charged)}</Text>
              </View>
            )}
            {stats.restaurant_charged != null && <Text variant="bodySmall" style={styles.lineNote}>{t('Not part of the hotel revenue')}</Text>}
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Money received')}</Text>
              <Text variant="titleMedium">{money(stats.money_received)}</Text>
            </View>
            {!!stats.received_with_restaurant && <Text variant="bodySmall" style={styles.lineNote}>{t('Includes payments of bills with restaurant charges')}</Text>}
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('ADR:')}</Text>
              <Text variant="titleMedium" style={styles.revenue}>
                {money(stats.adr)}
              </Text>
            </View>
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('RevPAR:')}</Text>
              <Text variant="titleMedium" style={styles.revenue}>
                {money(stats.revpar)}
              </Text>
            </View>
          </Card.Content>
        </Card>}

        <Card style={styles.card}>
          <Card.Title title={t('Reservations')} />
          <Card.Content>
            <View style={styles.statRow}>
              <View style={styles.stat}>
                <Text variant="headlineMedium">{Number(stats.arrivals ?? 0)}</Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Arrivals')}</Text>
              </View>
              <View style={styles.stat}>
                <Text variant="headlineMedium">{Number(stats.departures ?? 0)}</Text>
                <Text variant="bodySmall" style={styles.statName}>{t('Departures')}</Text>
              </View>
              <View style={styles.stat}>
                <Text variant="headlineMedium">{Number(stats.in_house ?? 0)}</Text>
                <Text variant="bodySmall" style={styles.statName}>{t('In House')}</Text>
              </View>
            </View>
          </Card.Content>
        </Card>
      </View>
    );
  };

  const renderOccupancyReport = () => {
    const report = occupancy?.data || {};
    const days: any[] = Array.isArray(report.data) ? report.data : [];
    const averages = report.averages || {};
    const latest = days.length > 0 ? days[days.length - 1] : {};
    const peak = days.reduce((max: number, d: any) => Math.max(max, Number(d.rooms_sold ?? 0)), 0);

    return (
      <Card style={styles.card}>
        <Card.Title title={t('Occupancy Report')} subtitle={t('{start} to {end}', { start: displayDate(range.start), end: displayDate(range.end) })} />
        <Card.Content>
          <DataTable>
            <DataTable.Header>
              <DataTable.Title>{t('Metric')}</DataTable.Title>
              <DataTable.Title numeric>{t('Value')}</DataTable.Title>
            </DataTable.Header>

            <DataTable.Row>
              <DataTable.Cell>{t('Average Occupancy')}</DataTable.Cell>
              <DataTable.Cell numeric>{numberOrDash(averages.occupancy, 1, '%')}</DataTable.Cell>
            </DataTable.Row>

            <DataTable.Row>
              <DataTable.Cell>{t('Rooms Sold (latest day)')}</DataTable.Cell>
              <DataTable.Cell numeric>{Number(latest.rooms_sold ?? 0)}</DataTable.Cell>
            </DataTable.Row>

            <DataTable.Row>
              <DataTable.Cell>{t('Peak Rooms Sold')}</DataTable.Cell>
              <DataTable.Cell numeric>{peak}</DataTable.Cell>
            </DataTable.Row>

            {financial && <>
              <DataTable.Row>
                <DataTable.Cell>{t('Average ADR')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(averages.adr)}</DataTable.Cell>
              </DataTable.Row>

              <DataTable.Row>
                <DataTable.Cell>{t('Average RevPAR')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(averages.revpar)}</DataTable.Cell>
              </DataTable.Row>
            </>}
          </DataTable>
        </Card.Content>
      </Card>
    );
  };

  const renderRevenueReport = () => {
    const data = revenue?.data?.totals || {};
    const averages = occupancy?.data?.averages || {};

    return (
      <View>
        <Card style={styles.card}>
          <Card.Title title={t('Revenue Breakdown')} subtitle={t('{start} to {end}', { start: displayDate(range.start), end: displayDate(range.end) })} />
          <Card.Content>
            <DataTable>
              <DataTable.Header>
                <DataTable.Title>{t('Category')}</DataTable.Title>
                <DataTable.Title numeric>{t('Amount')}</DataTable.Title>
              </DataTable.Header>

              <DataTable.Row>
                <DataTable.Cell>{t('Room Revenue')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(data.room_revenue)}</DataTable.Cell>
              </DataTable.Row>

              <DataTable.Row>
                <DataTable.Cell>{t('F&B Revenue')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(data.fb_revenue)}</DataTable.Cell>
              </DataTable.Row>

              <DataTable.Row>
                <DataTable.Cell>{t('Other Revenue')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(data.other_revenue)}</DataTable.Cell>
              </DataTable.Row>

              <DataTable.Row>
                <DataTable.Cell><Text style={styles.totalLabel}>{t('Total Revenue')}</Text></DataTable.Cell>
                <DataTable.Cell numeric>
                  <Text style={styles.totalValue}>{money(data.total ?? data.total_revenue)}</Text>
                </DataTable.Cell>
              </DataTable.Row>

              <DataTable.Row>
                <DataTable.Cell>{t('Money received')}</DataTable.Cell>
                <DataTable.Cell numeric>{money(data.money_received)}</DataTable.Cell>
              </DataTable.Row>
            </DataTable>
            {data.restaurant_charged != null && (
              <View style={styles.row}>
                <Text variant="bodyMedium" style={styles.rowName}>{t('Restaurant, charged to room')}</Text>
                <Text variant="titleMedium">{money(data.restaurant_charged)}</Text>
              </View>
            )}
            {data.restaurant_charged != null && <Text variant="bodySmall" style={styles.lineNote}>{t('Not part of the hotel revenue')}</Text>}
            {!!data.received_with_restaurant && <Text variant="bodySmall" style={styles.lineNote}>{t('Money received')}: {t('Includes payments of bills with restaurant charges')}</Text>}
          </Card.Content>
        </Card>

        <Card style={styles.card}>
          <Card.Title title={t('Key Metrics')} />
          <Card.Content>
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Average Daily Rate (ADR):')}</Text>
              <Text variant="titleMedium" style={styles.revenue}>
                {money(averages.adr)}
              </Text>
            </View>
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Revenue Per Available Room (RevPAR):')}</Text>
              <Text variant="titleMedium" style={styles.revenue}>
                {money(averages.revpar)}
              </Text>
            </View>
          </Card.Content>
        </Card>
      </View>
    );
  };

  return (
    <View style={styles.container}>
      <View style={styles.filters}>
        <FilterChips
          value={view}
          onChange={setView}
          options={[
            { value: 'daily', label: t('Daily') },
            { value: 'occupancy', label: t('Occupancy') },
            ...(financial ? [{ value: 'revenue', label: t('Revenue') }] : []),
          ]}
        />
      </View>

      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
      >
        {error ? (
          <ErrorMessage error={error} message={t('Failed to load reports')} onRetry={onRefresh} />
        ) : (
          <>
            {view === 'daily' && renderDailyStats()}
            {view === 'occupancy' && renderOccupancyReport()}
            {view === 'revenue' && financial && renderRevenueReport()}
          </>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  filters: {
    marginTop: 16,
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  statRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-around',
    gap: 12,
    marginVertical: 8,
  },
  stat: {
    flexGrow: 1,
    flexBasis: 90,
    alignItems: 'center',
  },
  statName: {
    color: C.muted,
    textAlign: 'center',
  },
  lineNote: {
    color: C.muted,
  },
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: 12,
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  rowName: { flexShrink: 1 },
  revenue: {
    color: C.ok,
    fontWeight: 'bold',
  },
  totalLabel: {
    fontWeight: 'bold',
    fontSize: 16,
  },
  totalValue: {
    fontWeight: 'bold',
    fontSize: 16,
    color: C.ok,
  },
});
