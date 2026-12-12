import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Chip, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { propertiesApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { useAuth } from '../../contexts/AuthContext';
import { usePermissions } from '../../hooks/usePermissions';

const FIELDS: [string, string][] = [
  ['code', 'Code'],
  ['property_type', 'Type'],
  ['star_rating', 'Stars'],
  ['address', 'Address'],
  ['city', 'City'],
  ['country', 'Country'],
  ['phone', 'Phone'],
  ['email', 'Email'],
  ['website', 'Website'],
  ['currency', 'Currency'],
  ['timezone', 'Time zone'],
  ['check_in_time', 'Check-in time'],
  ['check_out_time', 'Check-out time'],
  ['total_rooms', 'Rooms'],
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

  if (!id) return <ErrorMessage message="No property selected" />;
  if (isLoading) return <Loading message="Loading property..." />;
  if (error || !data?.data) return <ErrorMessage error={error} message="Failed to load property" onRetry={refetch} />;

  const p = data.data;
  const acting = user?.acting_property?.id === p.id;

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall" style={styles.flex}>{p.name}</Text>
            <Chip>{p.is_active ? 'Active' : 'Inactive'}</Chip>
          </View>
          {FIELDS.filter(([key]) => p[key] !== undefined && p[key] !== null && p[key] !== '').map(([key, label]) => (
            <View key={key} style={styles.row}>
              <Text variant="bodyMedium">{label}</Text>
              <Text variant="bodyMedium" style={styles.value}>{String(p[key])}</Text>
            </View>
          ))}
        </Card.Content>
      </Card>

      {isSystemAdmin && (
        <View style={styles.actions}>
          {acting ? (
            <Chip icon="check">Working on this property</Chip>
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
                  Alert.alert('Could not switch property', e?.message || 'Please try again.');
                } finally {
                  setSwitching(false);
                }
              }}
            >
              Work on this property
            </Button>
          )}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  card: { margin: 16 },
  header: { flexDirection: 'row', alignItems: 'center', marginBottom: 12 },
  flex: { flex: 1 },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6 },
  value: { fontWeight: 'bold', flexShrink: 1, textAlign: 'right', marginLeft: 12 },
  actions: { padding: 16 },
});
