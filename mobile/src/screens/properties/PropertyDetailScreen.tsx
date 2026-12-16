import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { propertiesApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { useAuth } from '../../contexts/AuthContext';
import { usePermissions } from '../../hooks/usePermissions';
import { msg, t, tCode } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

const FIELDS: [string, string][] = [
  ['code', msg('Code')],
  ['property_type', msg('Type')],
  ['star_rating', msg('Stars')],
  ['address', msg('Address')],
  ['city', msg('City')],
  ['country', msg('Country')],
  ['phone', msg('Phone')],
  ['email', msg('Email')],
  ['website', msg('Website')],
  ['currency', msg('Currency')],
  ['timezone', msg('Time zone')],
  ['check_in_time', msg('Check-in time')],
  ['check_out_time', msg('Check-out time')],
  ['no_show_percent', msg('No-show charge (%)')],
  ['total_rooms', msg('Rooms')],
];

// Read-only property details (changes are made on the web).
export default function PropertyDetailScreen({ route }: any) {
  const id = route.params?.id;
  const { user, selectProperty } = useAuth();
  const { isSystemAdmin } = usePermissions();
  const [switching, setSwitching] = React.useState(false);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['properties', id],
    queryFn: () => propertiesApi.get(id),
    enabled: !!id,
  });

  if (!id) return <ErrorMessage message={t('No property selected')} />;
  if (isLoading) return <Loading message={t('Loading property...')} />;
  if (error || !data?.data) return <ErrorMessage error={error} message={t('Failed to load property')} onRetry={refetch} />;

  const p = data.data;
  const acting = user?.acting_property?.id === p.id;

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall" style={styles.flex}>{p.name}</Text>
            <StatusBadge tone={p.is_active ? 'ok' : 'neutral'}>{p.is_active ? t('Active') : t('Inactive')}</StatusBadge>
          </View>
          {FIELDS.filter(([key]) => p[key] !== undefined && p[key] !== null && p[key] !== '').map(([key, label]) => (
            <View key={key} style={styles.row}>
              <Text variant="bodyMedium">{t(label)}</Text>
              <Text variant="bodyMedium" style={styles.value}>{key === 'property_type' ? tCode(p[key]) : key.endsWith('_time') ? String(p[key]).slice(0, 5) : String(p[key])}</Text>
            </View>
          ))}
        </Card.Content>
      </Card>

      {isSystemAdmin && (
        <View style={styles.actions}>
          {acting ? (
            <StatusBadge tone="brand" icon="check">{t('Working on this property')}</StatusBadge>
          ) : (
            <Button
              mode="contained"
              icon="swap-horizontal"
              loading={switching}
              disabled={switching}
              onPress={async () => {
                setSwitching(true);
                try {
                  await selectProperty(p.id);
                } catch (e: any) {
                  Alert.alert(t('Could not switch property'), e?.message || t('Please try again.'));
                } finally {
                  setSwitching(false);
                }
              }}
            >
              {t('Work on this property')}
            </Button>
          )}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  card: { margin: 16 },
  header: { flexDirection: 'row', alignItems: 'center', marginBottom: 12 },
  flex: { flex: 1 },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6 },
  value: { fontWeight: 'bold', flexShrink: 1, textAlign: 'right', marginLeft: 12 },
  actions: { padding: 16 },
});
