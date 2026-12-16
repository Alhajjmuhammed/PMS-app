import React, { useState } from 'react';
import { View, StyleSheet, FlatList, RefreshControl, Linking } from 'react-native';
import { Text, Card, Badge, Button } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { notificationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { pushPermission, registerForPushNotifications, rememberAsked, type PushPermission } from '../../services/notifications';
import { useAuth } from '../../contexts/AuthContext';
import { isSystemAdmin } from '../../utils/permissions';
import { t, tCode, tServer } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function NotificationListScreen({ navigation }: any) {
  const [filter, setFilter] = useState('all');
  const { user } = useAuth();
  const [permission, setPermission] = useState<PushPermission>('unavailable');
  const queryClient = useQueryClient();

  const { data: notifications, isLoading, error, refetch } = useQuery({
    queryKey: ['notifications'],
    queryFn: () => notificationsApi.list(),
  });

  const { data: unreadData, refetch: refetchUnread } = useQuery({
    queryKey: ['notifications', 'unread'],
    queryFn: () => notificationsApi.unread(),
  });

  const markReadMutation = useMutation({
    mutationFn: (id: number) => notificationsApi.markRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch, refetchUnread]);

  // Are notifications allowed on this phone? (read again after a visit to its settings)
  const mayRegister = !!user && !isSystemAdmin(user);
  React.useEffect(() => {
    let current = true;
    if (mayRegister) pushPermission().then((p) => { if (current) setPermission(p); });
    return () => { current = false; };
  }, [mayRegister, notifications]);

  const turnOn = async () => {
    if (permission === 'blocked') {
      Linking.openSettings().catch(() => undefined);
      return;
    }
    rememberAsked();
    await registerForPushNotifications({ ask: true });
    setPermission(await pushPermission());
  };

  const notificationsList: any[] = Array.isArray(notifications?.data) ? notifications.data : [];
  const unreadList: any[] | null = Array.isArray(unreadData?.data) ? unreadData.data : null;
  const unreadCount: number = unreadList
    ? (unreadList as any).count ?? unreadList.length
    : notificationsList.filter((n: any) => !n.is_read).length;

  const filteredNotifications = filter === 'unread'
    ? unreadList ?? notificationsList.filter((n: any) => !n.is_read)
    : filter === 'read' ? notificationsList.filter((n: any) => n.is_read) : notificationsList;

  const getTimeSince = (timestamp: string) => {
    if (!timestamp) return '';
    const now = new Date();
    const created = new Date(timestamp);
    const diff = Math.floor((now.getTime() - created.getTime()) / 1000);
    
    if (diff < 60) return t('Just now');
    if (diff < 3600) return t('{count}m ago', { count: Math.floor(diff / 60) });
    if (diff < 86400) return t('{count}h ago', { count: Math.floor(diff / 3600) });
    return t('{count}d ago', { count: Math.floor(diff / 86400) });
  };

  if (isLoading) return <Loading message={t('Loading notifications...')} />;
  if (error && !notifications) return <ErrorMessage error={error} message={t('Failed to load notifications')} onRetry={refetch} />;

  const renderNotification = ({ item }: any) => (
    <Card 
      style={[styles.card, !item.is_read && styles.unreadCard]}
      onPress={() => {
        if (!item.is_read) {
          markReadMutation.mutate(item.id);
        }
        navigation.navigate('NotificationDetail', { id: item.id });
      }}
    >
      <Card.Content>
        <View style={styles.header}>
          <View style={styles.headerLeft}>
            {!item.is_read && <Badge style={styles.badge} />}
            <Text variant="titleMedium" numberOfLines={2} style={styles.title}>
              {item.title ? tServer(item.title) : t('Notification')}
            </Text>
          </View>
          <StatusBadge code={item.priority || 'NORMAL'}>
            {tCode(item.priority || 'NORMAL')}
          </StatusBadge>
        </View>
        
        <Text variant="bodyMedium" numberOfLines={2} style={styles.message}>
          {tServer(item.message || '')}
        </Text>
        
        <View style={styles.footer}>
          <Text variant="bodySmall" style={styles.time}>
            {getTimeSince(item.created_at)}
          </Text>
          {!!item.notification_type && (
            <StatusBadge tone="brand">
              {String(item.notification_type)}
            </StatusBadge>
          )}
        </View>
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <View style={styles.summaryRow}>
            <View>
              <Text variant="headlineSmall" style={styles.onBrand}>{t('Notifications')}</Text>
              <Text variant="bodyMedium" style={styles.onBrand}>{t('{unreadCount} unread', { unreadCount })}</Text>
            </View>
            {unreadCount > 0 && (
              <Badge size={32} style={styles.summaryBadge}>{unreadCount}</Badge>
            )}
          </View>
        </Card.Content>
      </Card>

      {(permission === 'ask' || permission === 'blocked') && (
        <Card style={styles.permissionCard}>
          <Card.Content>
            <Text variant="bodyMedium">
              {t('This phone does not show notifications while the app is closed.')}
            </Text>
          </Card.Content>
          <Card.Actions>
            <Button onPress={turnOn}>{permission === 'blocked' ? t('Open phone settings') : t('Turn on')}</Button>
          </Card.Actions>
        </Card>
      )}

      <Segments
        value={filter}
        onValueChange={setFilter}
        buttons={[
          { value: 'all', label: t('All') },
          { value: 'unread', label: t('Unread') },
          { value: 'read', label: t('Read') },
        ]}
        style={styles.segmented}
      />

      <FlatList
        data={filteredNotifications}
        renderItem={renderNotification}
        keyExtractor={(item) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No notifications')}</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  permissionCard: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  summaryCard: {
    margin: 16,
    marginBottom: 8,
    backgroundColor: C.brand,
  },
  summaryRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  onBrand: {
    color: C.white,
  },
  summaryBadge: {
    backgroundColor: C.err,
  },
  segmented: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 12,
  },
  unreadCard: {
    borderLeftWidth: 4,
    borderLeftColor: C.brand,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  headerLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    gap: 8,
  },
  badge: {
    backgroundColor: C.brand,
  },
  title: {
    flexShrink: 1,
  },
  message: {
    color: C.muted,
    marginBottom: 8,
  },
  footer: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  time: {
    color: C.muted,
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
