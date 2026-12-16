import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, Divider, List } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { guestsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { GUEST_ID_PERMISSION } from '../../utils/guestId';
import { moneyOrDash } from '../../utils/format';
import { msg, t } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

/** The kinds the web form offers (the app takes any text). */
const ID_TYPES: Record<string, string> = {
  PASSPORT: msg('Passport'), NATIONAL_ID: msg('National ID'), DRIVING_LICENSE: msg("Driver's License"),
  RESIDENCE_PERMIT: msg('Residence Permit'), OTHER: msg('Other'),
};

export default function GuestDetailScreen({ route, navigation }: any) {
  const { id } = route.params;
  const { can, canDo, canAccessScreen } = usePermissions();
  // ID type / number only with guests.documents (the server leaves them out otherwise)
  const canSeeId = can(GUEST_ID_PERMISSION);
  const queryClient = useQueryClient();

  const { data: guest, isLoading, error, refetch } = useQuery({
    queryKey: ['guests', id],
    queryFn: () => guestsApi.get(id),
  });

  const deleteMutation = useMutation({
    mutationFn: () => guestsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['guests'] });
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert(t('Could not delete guest'), e?.message || t('Please try again.')),
  });

  const askDelete = () =>
    Alert.alert(t('Delete guest?'), t('This cannot be undone.'), [
      { text: t('Keep'), style: 'cancel' },
      { text: t('Delete'), style: 'destructive', onPress: () => deleteMutation.mutate() },
    ]);

  if (isLoading) return <Loading message={t('Loading guest...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load guest')} onRetry={refetch} />;

  const g = guest?.data;
  if (!g) return <ErrorMessage message={t('Guest not found')} onRetry={refetch} />;
  const preferences: any[] = Array.isArray(g.preferences) ? g.preferences : [];

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall">{g.full_name || `${g.first_name || ''} ${g.last_name || ''}`}</Text>
            {Number(g.vip_level) > 0 && (
              <StatusBadge tone="warn" icon="star">{t('VIP {vip_level}', { vip_level: g.vip_level })}</StatusBadge>
            )}
          </View>
          
          {!!g.is_blacklisted && (
            <StatusBadge tone="err" icon="alert">{t('Blacklisted')}</StatusBadge>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Contact Information')} />
        <Card.Content>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Email:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{g.email || '-'}</Text>
          </View>
          {!!g.phone && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Phone:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>{g.phone}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Personal Details')} />
        <Card.Content>
          {!!g.date_of_birth && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Date of Birth:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>{displayDate(g.date_of_birth)}</Text>
            </View>
          )}
          {!!g.gender && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Gender:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>{g.gender}</Text>
            </View>
          )}
          {!!g.nationality && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Nationality:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>{g.nationality}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {!!(g.address || g.city || g.country) && (
        <Card style={styles.card}>
          <Card.Title title={t('Address')} />
          <Card.Content>
            {!!g.address && <Text variant="bodyMedium">{g.address}</Text>}
            <Text variant="bodyMedium">
              {[g.city, g.state, g.country, g.postal_code].filter(Boolean).join(', ')}
            </Text>
          </Card.Content>
        </Card>
      )}

      {canSeeId && !!(g.id_type || g.id_number) && (
        <Card style={styles.card}>
          <Card.Title title={t('Identification')} />
          <Card.Content>
            {!!g.id_type && (
              <View style={styles.row}>
                <Text variant="bodyMedium">{t('ID Type:')}</Text>
                <Text variant="bodyMedium" style={styles.value}>{t(ID_TYPES[g.id_type] ?? g.id_type)}</Text>
              </View>
            )}
            {!!g.id_number && (
              <View style={styles.row}>
                <Text variant="bodyMedium">{t('ID Number:')}</Text>
                <Text variant="bodyMedium" style={styles.value}>{g.id_number}</Text>
              </View>
            )}
          </Card.Content>
        </Card>
      )}

      <Card style={styles.card}>
        <Card.Title title={t('Guest Statistics')} />
        <Card.Content>
          <View style={styles.statRow}>
            <View style={styles.stat}>
              <Text variant="titleLarge">{Number(g.total_stays ?? 0)}</Text>
              <Text variant="labelSmall">{t('Total Stays')}</Text>
            </View>
            <View style={styles.stat}>
              <Text variant="titleLarge" style={styles.revenue}>
                {moneyOrDash(g.total_revenue)}
              </Text>
              <Text variant="labelSmall">{t('Total Revenue')}</Text>
            </View>
          </View>
        </Card.Content>
      </Card>

      {preferences.length > 0 && (
        <Card style={styles.card}>
          <Card.Title title={t('Preferences')} />
          <Card.Content>
            {preferences.map((pref: any, index: number) => (
              <List.Item
                key={pref.id ?? index}
                title={String(pref.preference ?? '')}
                description={t(pref.category_display || pref.category || '')}
                left={props => <List.Icon {...props} icon="heart" />}
              />
            ))}
          </Card.Content>
        </Card>
      )}

      <View style={styles.actions}>
        {canAccessScreen('CreateReservation') && (
          <Button
            mode="contained"
            onPress={() => navigation.navigate('Reservations', { screen: 'CreateReservation', params: { guestId: id } })}
            style={styles.button}
          >
            {t('Create Reservation')}
          </Button>
        )}
        {canAccessScreen('GuestEdit') && (
          <Button
            mode="outlined"
            onPress={() => navigation.navigate('GuestEdit', { id })}
            style={styles.button}
          >
            {t('Edit Guest')}
          </Button>
        )}
        {canDo('guest.delete') && (
          <Button
            mode="outlined"
            onPress={askDelete}
            loading={deleteMutation.isPending}
            disabled={deleteMutation.isPending}
            textColor={C.err}
            style={styles.button}
          >
            {t('Delete Guest')}
          </Button>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  value: {
    fontWeight: 'bold',
    flex: 1,
    textAlign: 'right',
  },
  statRow: {
    flexDirection: 'row',
    justifyContent: 'space-around',
  },
  stat: {
    alignItems: 'center',
  },
  revenue: {
    color: C.ok,
  },
  actions: {
    padding: 16,
    gap: 12,
  },
  button: {
    marginVertical: 4,
  },
});
