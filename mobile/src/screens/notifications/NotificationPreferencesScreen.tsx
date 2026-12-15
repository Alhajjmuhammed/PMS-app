import React from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { Card, List, Snackbar, Switch, Text } from 'react-native-paper';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { notificationsApi } from '../../services/apiServices';
import { ErrorMessage, Loading } from '../../components';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { C } from '../../theme';
import { t } from '../../i18n';

interface Preferences {
  /** Can the server send to phones at all? */
  push_ready: boolean;
  kinds: { kind: string; name: string; description: string; on: boolean }[];
}

const KEY = ['notificationPreferences'];

/** The signed-in person's own choices, kept on the server: the same ones as on the web. */
export default function NotificationPreferencesScreen() {
  const queryClient = useQueryClient();
  const [problem, setProblem] = React.useState('');
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: KEY,
    queryFn: () => notificationsApi.preferences(),
  });
  const save = useMutation({
    mutationFn: ({ kind, on }: { kind: string; on: boolean }) => notificationsApi.savePreferences({ [kind]: on }),
    // (an answer that was on its way must not put the old choice back)
    onMutate: () => queryClient.cancelQueries({ queryKey: KEY }),
    onSuccess: (answer) => queryClient.setQueryData(KEY, answer),
    onError: (e: any) => setProblem(e?.message || t('Not saved. Please try again.')),
  });
  // Changed on the web meanwhile? (not while a choice is being saved)
  const { refreshing, onRefresh } = useAutoRefresh([!save.isPending && refetch]);

  const preferences: Preferences | undefined = data?.data;
  if (isLoading) return <Loading message={t('Loading your choices...')} />;
  if (!preferences) return <ErrorMessage error={error} message={t('Failed to load your choices')} onRetry={refetch} />;

  return (
    <>
      <ScrollView style={styles.container} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}>
        <Card style={styles.card}>
          <Card.Content>
            <List.Section>
              <List.Subheader>{t('Tell me about')}</List.Subheader>
              {preferences.kinds.length === 0 && (
                <Text variant="bodyMedium" style={styles.text}>{t('There are no notifications for your work at the moment.')}</Text>
              )}
              {preferences.kinds.map(({ kind, name, description, on }) => {
                const shown = save.isPending && save.variables?.kind === kind ? save.variables.on : on;
                return (
                  <List.Item
                    key={kind}
                    title={t(name)}
                    description={t(description)}
                    titleNumberOfLines={2}
                    descriptionNumberOfLines={4}
                    // The whole row is the switch, for a finger and for a screen reader
                    onPress={() => save.mutate({ kind, on: !on })}
                    disabled={save.isPending}
                    accessibilityRole="switch"
                    accessibilityState={{ checked: shown, disabled: save.isPending }}
                    accessibilityLabel={`${t(name)}. ${t(description)}`}
                    right={() => (
                      <View pointerEvents="none" style={styles.switch}><Switch value={shown} disabled={save.isPending} /></View>
                    )}
                  />
                );
              })}
            </List.Section>
          </Card.Content>
        </Card>
        <Text variant="bodySmall" style={styles.note}>
          {preferences.push_ready
            ? t('The same choices count for the web and for every phone where you are signed in.')
            : t('The hotel server does not send notifications to phones at the moment. You see them in the list in this app and on the web.')}
        </Text>
      </ScrollView>
      <Snackbar visible={!!problem} onDismiss={() => setProblem('')}>{problem}</Snackbar>
    </>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  card: {
    margin: 16,
  },
  text: {
    paddingHorizontal: 16,
  },
  switch: {
    alignSelf: 'center',
  },
  note: {
    marginHorizontal: 24,
    marginBottom: 24,
    color: C.muted,
  },
});
