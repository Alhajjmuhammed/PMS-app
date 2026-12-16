import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, Divider, TextInput } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { housekeepingApi } from '../../services/api';
import { useNavigation, useRoute } from '@react-navigation/native';
import { useAuth } from '../../contexts/AuthContext';
import { canEditHousekeepingTask, canWorkOnHousekeepingTask } from '../../utils/permissions';
import { ErrorMessage, Loading } from '../../components';
import { t, tCode } from '../../i18n';
import { useTypedWork } from '../../hooks/useTypedWork';
import { displayDate } from '../../utils/dates';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function HousekeepingTaskScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const queryClient = useQueryClient();
  const { taskId } = route.params;
  const { user } = useAuth();

  const [notes, setNotes] = React.useState('');
  const saved = useTypedWork(notes.trim() !== '');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['housekeepingTask', taskId],
    queryFn: () => housekeepingApi.getTaskDetail(taskId),
  });

  const startMutation = useMutation({
    mutationFn: () => housekeepingApi.startTask(taskId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['housekeepingTask', taskId] });
      queryClient.invalidateQueries({ queryKey: ['housekeepingTasks'] });
    },
    onError: (error: any) => Alert.alert(t('Error'), error?.message || t('Failed to start task')),
  });

  const completeMutation = useMutation({
    // The complete action reads no body: notes are added to the task first (PATCH,
    // which needs housekeeping.tasks - the notes field is shown only then)
    mutationFn: async () => {
      const extra = notes.trim();
      if (extra && canEditHousekeepingTask(user, task)) {
        const current = String(task?.notes || '').trim();
        await housekeepingApi.updateTask(taskId, { notes: current ? `${current}\n${extra}` : extra });
      }
      return housekeepingApi.completeTask(taskId);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['housekeepingTask', taskId] });
      queryClient.invalidateQueries({ queryKey: ['housekeepingTasks'] });
      saved();
      Alert.alert(t('Success'), t('Task completed!'), [
        { text: t('OK'), onPress: () => navigation.goBack() },
      ]);
    },
    onError: (error: any) => Alert.alert(t('Error'), error?.message || t('Failed to complete task')),
  });

  const task = data?.data;

  if (error) {
    return <ErrorMessage error={error} message={t('Failed to load task')} onRetry={refetch} />;
  }
  if (isLoading || !task) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading...')}</Text>
      </View>
    );
  }

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineMedium">{t('Room {room_number}', { room_number: task.room_number })}</Text>
            <StatusBadge code={task.status}>
              {tCode(task.status)}
            </StatusBadge>
          </View>

          <Text variant="bodyLarge" style={styles.roomType}>
            {task.room_type || ''}
          </Text>

          <Divider style={styles.divider} />

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Task Type:')}</Text>
            <Text variant="bodyMedium">{tCode(task.task_type)}</Text>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Priority:')}</Text>
            <StatusBadge code={task.priority}>{tCode(task.priority)}</StatusBadge>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Assigned To:')}</Text>
            <Text variant="bodyMedium">{task.assigned_to_name || t('Unassigned')}</Text>
          </View>

          {!!task.scheduled_date && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Scheduled:')}</Text>
              <Text variant="bodyMedium">{displayDate(task.scheduled_date)}</Text>
            </View>
          )}

          {!!task.special_instructions && (
            <>
              <Divider style={styles.divider} />
              <Text variant="bodyMedium" style={styles.label}>{t('Special Instructions:')}</Text>
              <Text variant="bodyMedium" style={styles.instructions}>
                {task.special_instructions}
              </Text>
            </>
          )}
        </Card.Content>
      </Card>

      {task.status === 'IN_PROGRESS' && canWorkOnHousekeepingTask(user, task, 'complete')
        && canEditHousekeepingTask(user, task) && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.sectionTitle}>
              {t('Completion Notes')}
            </Text>
            <TextInput
              mode="outlined"
              multiline
              numberOfLines={4}
              placeholder={t('Add any notes about the task...')}
              value={notes}
              onChangeText={setNotes}
              style={styles.notesInput}
            />
          </Card.Content>
        </Card>
      )}

      <View style={styles.actions}>
        {task.status === 'PENDING' && canWorkOnHousekeepingTask(user, task, 'start') && (
          <Button
            mode="contained"
            onPress={() => startMutation.mutate()}
            loading={startMutation.isPending}
            disabled={startMutation.isPending}
            icon="play"
            style={styles.button}
          >
            {t('Start Task')}
          </Button>
        )}

        {task.status === 'IN_PROGRESS' && canWorkOnHousekeepingTask(user, task, 'complete') && (
          <Button
            mode="contained"
            onPress={() => completeMutation.mutate()}
            loading={completeMutation.isPending}
            disabled={completeMutation.isPending}
            icon="check"
            style={styles.button}
          >
            {t('Complete Task')}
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
    alignItems: 'center',
  },
  roomType: {
    color: C.muted,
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
    color: C.muted,
  },
  instructions: {
    marginTop: 8,
    color: C.warn,
  },
  sectionTitle: {
    marginBottom: 12,
  },
  notesInput: {
    backgroundColor: C.white,
  },
  actions: {
    padding: 16,
  },
  button: {
    paddingVertical: 8,
  },
});
