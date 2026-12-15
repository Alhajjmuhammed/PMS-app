import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl, Alert } from 'react-native';
import { Text, Card, Chip, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { propertiesApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { useAuth } from '../../contexts/AuthContext';
import { usePermissions } from '../../hooks/usePermissions';
import { t } from '../../i18n';

// Properties are created / changed on the web; the mobile app lists them and
// lets a system admin choose the property he works on (X-Property-Id).
export default function PropertyListScreen({ navigation }: any) {
  const { user, selectProperty } = useAuth();
  const { isSystemAdmin } = usePermissions();
  const actingId = user?.acting_property?.id ?? null;
  const [switching, setSwitching] = React.useState<number | 'none' | null>(null);

  const { data: properties, isLoading, error, refetch } = useQuery({
    queryKey: ['properties'],
    queryFn: () => propertiesApi.list(),
  });

  const choose = async (id: number | null) => {
    setSwitching(id ?? 'none');
    try {
      await selectProperty(id);
    } catch (e: any) {
      Alert.alert(t('Could not switch property'), e?.message || t('Please try again.'));
    } finally {
      setSwitching(null);
    }
  };

  if (isLoading) return <Loading message={t('Loading properties...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load properties')} onRetry={refetch} />;

  const propertiesList: any[] = Array.isArray(properties?.data) ? properties.data : [];

  const renderProperty = ({ item }: any) => (
    <Card style={styles.card} onPress={() => navigation.navigate('PropertyDetail', { id: item.id })}>
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleLarge">{item.name}</Text>
          <Chip 
            icon={item.is_active ? 'check-circle' : 'circle-outline'}
            style={{ backgroundColor: item.is_active ? '#4caf50' : '#9e9e9e' }}
            textStyle={{ color: 'white' }}
          >
            {item.is_active ? t('Active') : t('Inactive')}
          </Chip>
        </View>
        
        {!!item.code && (
          <Text variant="bodyMedium" style={styles.code}>
            {t('Code: {code}', { code: item.code })}
          </Text>
        )}
        
        {!!(item.address || item.city || item.country) && (
          <Text variant="bodySmall" style={styles.address}>
            {[item.address, item.city, item.country].filter(Boolean).join(', ')}
          </Text>
        )}
        
        <View style={styles.statsRow}>
          <View style={styles.stat}>
            <Text variant="titleMedium">{Number(item.total_rooms ?? 0)}</Text>
            <Text variant="bodySmall">{t('Rooms')}</Text>
          </View>
          {!!item.phone && (
            <View style={styles.stat}>
              <Text variant="bodySmall">{item.phone}</Text>
            </View>
          )}
        </View>
        {isSystemAdmin && (
          actingId === item.id ? (
            <Chip icon="check" style={styles.acting}>{t('Working on this property')}</Chip>
          ) : (
            <Button
              mode="outlined"
              icon="swap-horizontal"
              style={styles.acting}
              loading={switching === item.id}
              disabled={switching !== null}
              onPress={() => choose(item.id)}
            >
              {t('Work on this property')}
            </Button>
          )
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">{t('Properties')}</Text>
          <Text variant="titleLarge" style={styles.count}>{propertiesList.length}</Text>
          {isSystemAdmin && (
            <Text variant="bodyMedium" style={styles.countSub}>
              {user?.acting_property ? t('Working on: {name}', { name: user.acting_property.name }) : t('Choose the property to work on')}
            </Text>
          )}
        </Card.Content>
        {isSystemAdmin && !!actingId && (
          <Card.Actions>
            <Button textColor="white" disabled={switching !== null} onPress={() => choose(null)}>
              {t('Stop working on a property')}
            </Button>
          </Card.Actions>
        )}
      </Card>

      <FlatList
        data={propertiesList}
        renderItem={renderProperty}
        keyExtractor={(item) => String(item.id)}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No properties found')}</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  summaryCard: {
    margin: 16,
    backgroundColor: '#1a73e8',
  },
  count: {
    color: 'white',
    fontWeight: 'bold',
    marginTop: 8,
  },
  countSub: {
    color: 'white',
    marginTop: 4,
  },
  acting: {
    marginTop: 12,
    alignSelf: 'flex-start',
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 12,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  code: {
    color: '#666',
    marginBottom: 4,
  },
  address: {
    color: '#999',
    marginBottom: 12,
  },
  statsRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  stat: {
    alignItems: 'center',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
  fab: {
    position: 'absolute',
    margin: 16,
    right: 0,
    bottom: 0,
    backgroundColor: '#1a73e8',
  },
});
