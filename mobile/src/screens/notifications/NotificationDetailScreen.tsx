import React from 'react';
import { View, StyleSheet, ScrollView } from 'react-native';
import { Text, Card, Chip, Button } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { notificationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { notificationTarget } from '../../utils/notificationLinks';
import { hotelTime } from '../../utils/dates';
import { dateLocale, t, tCode } from '../../i18n';

export default function NotificationDetailScreen({ route, navigation }: any) {
  const { canAccessScreen } = usePermissions();
  const { id } = route.params;
  const queryClient = useQueryClient();

  const { data: notification, isLoading, error, refetch } = useQuery({
    queryKey: ['notifications', id],
    queryFn: () => notificationsApi.get(id),
  });

  const markReadMutation = useMutation({
    mutationFn: () => notificationsApi.markRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  React.useEffect(() => {
    const notif = notification?.data;
    if (notif && !notif.is_read) {
      markReadMutation.mutate();
    }
  }, [notification]);

  if (isLoading) return <Loading message={t('Loading notification...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load notification')} onRetry={refetch} />;

  const notif = notification?.data;
  if (!notif) return <ErrorMessage message={t('Notification not found')} onRetry={refetch} />;
  const priority = notif.priority || 'NORMAL';
  // The record the notification is about (`link`), if the app has a screen for it
  // and the user may open it - otherwise no button at all.
  const target = notificationTarget(notif.link);
  const canOpenTarget = !!target && canAccessScreen(target.tab) && canAccessScreen(target.screen);

  const getPriorityColor = (priority: string) => {
    const colors: any = {
      URGENT: '#f44336',
      HIGH: '#ff9800',
      NORMAL: '#2196f3',
      LOW: '#9e9e9e',
    };
    return colors[priority] || '#2196f3';
  };

  const formatDate = (timestamp: string) => {
    if (!timestamp) return '';
    const date = hotelTime(timestamp);
    return date.toLocaleString(dateLocale(), {
      year: 'numeric',
      month: 'long',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Chip 
              style={{ backgroundColor: getPriorityColor(priority) }}
              textStyle={{ color: 'white' }}
            >
              {t('Priority: {priority}', { priority: tCode(priority) })}
            </Chip>
            {!!notif.is_read && (
              <Chip icon="check" style={styles.readChip}>
                {t('Read')}
              </Chip>
            )}
          </View>

          <Text variant="headlineSmall" style={styles.title}>
            {notif.title || t('Notification')}
          </Text>

          {!!notif.notification_type && (
            <Chip icon="label" style={styles.typeChip}>
              {String(notif.notification_type)}
            </Chip>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Message')} />
        <Card.Content>
          <Text variant="bodyLarge">{notif.message || ''}</Text>
        </Card.Content>
      </Card>

      {canOpenTarget && (
        <Card style={styles.card}>
          <Card.Content>
            <Button
              mode="contained"
              icon="open-in-new"
              onPress={() => navigation.navigate(target!.tab, { screen: target!.screen, params: target!.params })}
            >
              {t('View')}
            </Button>
          </Card.Content>
        </Card>
      )}

      <Card style={styles.card}>
        <Card.Title title={t('Details')} />
        <Card.Content>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Sent:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>
              {formatDate(notif.created_at)}
            </Text>
          </View>
          
          {!!notif.read_at && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Read:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>
                {formatDate(notif.read_at)}
              </Text>
            </View>
          )}

          {!!notif.sender_name && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('From:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>
                {notif.sender_name}
              </Text>
            </View>
          )}
        </Card.Content>
      </Card>

    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    gap: 8,
    marginBottom: 16,
  },
  title: {
    marginBottom: 12,
  },
  typeChip: {
    backgroundColor: '#e3f2fd',
    alignSelf: 'flex-start',
  },
  readChip: {
    backgroundColor: '#4caf50',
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
  actions: {
    padding: 16,
  },
});
