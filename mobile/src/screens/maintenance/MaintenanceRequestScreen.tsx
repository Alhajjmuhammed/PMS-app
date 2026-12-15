import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, Chip, Divider, TextInput, Portal, Dialog, List } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { maintenanceApi, AssignableStaff } from '../../services/api';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useAuth } from '../../contexts/AuthContext';
import { usePermissions } from '../../hooks/usePermissions';
import { canWorkOnMaintenanceRequest } from '../../utils/permissions';
import { ErrorMessage } from '../../components';
import { hotelTime } from '../../utils/dates';
import { dateLocale, t, tCode } from '../../i18n';

export default function MaintenanceRequestScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const queryClient = useQueryClient();
  const { requestId } = route.params;
  const { user } = useAuth();
  const { canDo } = usePermissions();
  // The picker uses /maintenance/assignable-staff/ (maintenance.assign is enough)
  const canAssign = canDo('maintenance.assign');
  const [assignOpen, setAssignOpen] = React.useState(false);

  const [notes, setNotes] = React.useState('');
  const [cost, setCost] = React.useState('');
  const [hours, setHours] = React.useState('');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['maintenanceRequest', requestId],
    queryFn: () => maintenanceApi.getRequestDetail(requestId),
  });

  const startMutation = useMutation({
    mutationFn: () => maintenanceApi.startRequest(requestId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequest', requestId] });
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequests'] });
    },
    onError: (error: any) => {
      Alert.alert(t('Error'), error?.message || t('Failed to start request'));
    },
  });

  const refreshRequest = () => {
    queryClient.invalidateQueries({ queryKey: ['maintenanceRequest', requestId] });
    queryClient.invalidateQueries({ queryKey: ['maintenanceRequests'] });
  };

  const claimMutation = useMutation({
    mutationFn: () => maintenanceApi.claimRequest(requestId),
    onSuccess: refreshRequest,
    onError: (error: any) => Alert.alert(t('Error'), error?.message || t('Failed to claim request')),
  });

  const staffQuery = useQuery({
    queryKey: ['staff', 'assignable'],
    queryFn: () => maintenanceApi.getAssignableStaff(),
    enabled: assignOpen && canAssign,
  });
  const staff: AssignableStaff[] = Array.isArray(staffQuery.data?.data) ? staffQuery.data!.data : [];

  const assignMutation = useMutation({
    mutationFn: (userId: number) => maintenanceApi.assignRequest(requestId, userId),
    onSuccess: () => {
      setAssignOpen(false);
      refreshRequest();
    },
    onError: (error: any) => Alert.alert(t('Error'), error?.message || t('Failed to assign request')),
  });

  const completeMutation = useMutation({
    // Server fields (CompleteMaintenanceView): resolution_notes, parts_cost, labor_hours
    mutationFn: () =>
      maintenanceApi.completeRequest(requestId, {
        resolution_notes: notes.trim(),
        ...(cost.trim() ? { parts_cost: cost.trim() } : {}),
        ...(hours.trim() ? { labor_hours: hours.trim() } : {}),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequest', requestId] });
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequests'] });
      Alert.alert(t('Success'), t('Request completed!'), [
        { text: t('OK'), onPress: () => navigation.goBack() },
      ]);
    },
    onError: (error: any) => {
      Alert.alert(t('Error'), error?.message || t('Failed to complete request'));
    },
  });

  // Detail endpoint returns the request itself, with its logs nested
  const request = data?.data;
  const logs: any[] = Array.isArray(request?.logs) ? request.logs : [];

  if (error) {
    return <ErrorMessage error={error} message={t('Failed to load request')} onRetry={refetch} />;
  }
  if (isLoading || !request) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading...')}</Text>
      </View>
    );
  }

  // Others' requests need maintenance.supervise; unassigned ones may be started (taken)
  const canStart = canWorkOnMaintenanceRequest(user, request, 'start');
  const canWork = canWorkOnMaintenanceRequest(user, request);
  const unassigned = request.assigned_to === null || request.assigned_to === undefined;
  const open = ['PENDING', 'ASSIGNED', 'ON_HOLD'].includes(request.status);

  const getPriorityColor = (priority: string) => {
    switch (priority) {
      case 'EMERGENCY':
        return '#d32f2f';
      case 'HIGH':
        return '#f44336';
      case 'MEDIUM':
        return '#ff9800';
      case 'LOW':
        return '#4caf50';
      default:
        return '#9e9e9e';
    }
  };

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall">{request.title}</Text>
            <Chip
              style={{ backgroundColor: getPriorityColor(request.priority) }}
              textStyle={{ color: '#fff' }}
            >
              {tCode(request.priority)}
            </Chip>
          </View>

          <Text variant="bodySmall" style={styles.requestNumber}>
            {request.request_number}
          </Text>

          <Divider style={styles.divider} />

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Location:')}</Text>
            <Text variant="bodyMedium">
              {request.room_number ? t('Room {room_number}', { room_number: request.room_number }) : request.location || '-'}
            </Text>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Category:')}</Text>
            <Chip compact>{tCode(request.request_type || request.category || 'GENERAL')}</Chip>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Status:')}</Text>
            <Chip compact>{tCode(request.status)}</Chip>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Reported by:')}</Text>
            <Text variant="bodyMedium">{request.reported_by_name || '-'}</Text>
          </View>

          {!!request.assigned_to_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Assigned to:')}</Text>
              <Text variant="bodyMedium">{request.assigned_to_name}</Text>
            </View>
          )}

          <Divider style={styles.divider} />

          <Text variant="bodyMedium" style={styles.label}>{t('Description:')}</Text>
          <Text variant="bodyMedium" style={styles.description}>
            {request.description || ''}
          </Text>
        </Card.Content>
      </Card>

      {/* Activity Log */}
      {logs.length > 0 && (
        <Card style={styles.card}>
          <Card.Title title={t('Activity Log')} />
          <Card.Content>
            {logs.map((log: any, index: number) => (
              <View key={log.id || index} style={styles.logItem}>
                <View style={styles.logHeader}>
                  <Text variant="bodyMedium" style={{ fontWeight: 'bold' }}>
                    {tCode(log.action)}
                  </Text>
                  <Text variant="bodySmall" style={styles.logTime}>
                    {log.timestamp ? hotelTime(log.timestamp).toLocaleString(dateLocale('en-GB'), { dateStyle: 'medium', timeStyle: 'short' }) : ''}
                  </Text>
                </View>
                {!!log.notes && (
                  <Text variant="bodySmall" style={styles.logNotes}>
                    {log.notes}
                  </Text>
                )}
                <Text variant="bodySmall" style={styles.logBy}>
                  {t('By: {user_name}', { user_name: log.user_name || log.performed_by_name || '-' })}
                </Text>
              </View>
            ))}
          </Card.Content>
        </Card>
      )}

      {/* Completion Form */}
      {request.status === 'IN_PROGRESS' && canWork && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.sectionTitle}>
              {t('Complete Request')}
            </Text>
            <TextInput
              mode="outlined"
              label={t('Resolution Notes')}
              multiline
              numberOfLines={4}
              placeholder={t('Describe the work done...')}
              value={notes}
              onChangeText={setNotes}
              style={styles.input}
            />
            <TextInput
              mode="outlined"
              label={t('Parts Cost (optional)')}
              keyboardType="decimal-pad"
              value={cost}
              onChangeText={setCost}
              style={styles.input}
            />
            <TextInput
              mode="outlined"
              label={t('Labour Hours (optional)')}
              keyboardType="decimal-pad"
              value={hours}
              onChangeText={setHours}
              style={styles.input}
            />
          </Card.Content>
        </Card>
      )}

      <View style={styles.actions}>
        {request.status === 'PENDING' && unassigned && canDo('maintenance.claim') && (
          <Button
            mode="outlined"
            onPress={() => claimMutation.mutate()}
            loading={claimMutation.isPending}
            disabled={claimMutation.isPending}
            icon="hand-back-right"
            style={styles.button}
          >
            {t('Take This Request')}
          </Button>
        )}

        {open && canAssign && (
          <Button
            mode="outlined"
            onPress={() => setAssignOpen(true)}
            icon="account-arrow-right"
            style={styles.button}
          >
            {unassigned ? t('Assign') : t('Reassign')}
          </Button>
        )}

        {(request.status === 'PENDING' || request.status === 'ASSIGNED') && canStart && (
          <Button
            mode="contained"
            onPress={() => startMutation.mutate()}
            loading={startMutation.isPending}
            icon="play"
            style={styles.button}
          >
            {t('Start Work')}
          </Button>
        )}

        {request.status === 'IN_PROGRESS' && canWork && (
          <Button
            mode="contained"
            onPress={() => {
              if (!notes.trim()) {
                Alert.alert(t('Resolution notes required'), t('Describe the work done before completing.'));
                return;
              }
              for (const [label, value] of [[t('Parts cost'), cost], [t('Labour hours'), hours]]) {
                const n = Number(value.trim());
                if (value.trim() && !(Number.isFinite(n) && n >= 0)) {
                  Alert.alert(t('Invalid number'), t('{label} must be a number of 0 or more.', { label }));
                  return;
                }
              }
              completeMutation.mutate();
            }}
            loading={completeMutation.isPending}
            icon="check"
            style={styles.button}
          >
            {t('Complete Request')}
          </Button>
        )}
      </View>

      <Portal>
        <Dialog visible={assignOpen} onDismiss={() => setAssignOpen(false)}>
          <Dialog.Title>{t('Assign to')}</Dialog.Title>
          <Dialog.ScrollArea style={styles.assignList}>
            <ScrollView>
              {staffQuery.isLoading && <Text style={styles.assignInfo}>{t('Loading staff...')}</Text>}
              {!!staffQuery.error && (
                <Text style={styles.assignInfo}>{(staffQuery.error as any)?.message || t('Failed to load staff')}</Text>
              )}
              {staff.map((u) => (
                <List.Item
                  key={u.id}
                  title={u.name || u.email}
                  description={u.role || ''}
                  onPress={() => assignMutation.mutate(u.id)}
                  disabled={assignMutation.isPending}
                />
              ))}
            </ScrollView>
          </Dialog.ScrollArea>
          <Dialog.Actions>
            <Button onPress={() => setAssignOpen(false)}>{t('Cancel')}</Button>
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  assignList: {
    maxHeight: 360,
    paddingHorizontal: 0,
  },
  assignInfo: {
    padding: 16,
  },
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  loading: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  requestNumber: {
    color: '#666',
    marginTop: 4,
  },
  divider: {
    marginVertical: 16,
  },
  detailRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 12,
  },
  label: {
    color: '#666',
  },
  description: {
    marginTop: 8,
  },
  logItem: {
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: '#eee',
  },
  logHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  logTime: {
    color: '#666',
  },
  logNotes: {
    marginTop: 4,
  },
  logBy: {
    color: '#666',
    marginTop: 4,
  },
  sectionTitle: {
    marginBottom: 12,
  },
  input: {
    marginBottom: 12,
    backgroundColor: '#fff',
  },
  actions: {
    padding: 16,
  },
  button: {
    paddingVertical: 8,
  },
});
