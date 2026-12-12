import React, { useState, useEffect } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, TextInput, Button, HelperText } from 'react-native-paper';
import { useMutation, useQueryClient, useQuery } from '@tanstack/react-query';
import { reservationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { validators, sanitizeInput } from '../../utils/validation';
import { guestName, roomTypeName } from '../../utils/format';

/**
 * Edits the fields the backend allows on a booking. Status changes go through
 * the Confirm / Cancel / Check-in / Check-out actions, and the room is chosen
 * at check-in. Date changes are re-checked for availability and re-priced by
 * the server.
 */
export default function ReservationEditScreen({ route, navigation }: any) {
  const { id } = route.params;
  const queryClient = useQueryClient();

  const [formData, setFormData] = useState({
    check_in_date: '',
    check_out_date: '',
    adults: '1',
    children: '0',
    special_requests: '',
  });

  const { data: reservation, isLoading, error, refetch } = useQuery({
    queryKey: ['reservations', id],
    queryFn: () => reservationsApi.get(id),
  });
  const res = reservation?.data;

  useEffect(() => {
    if (res) {
      setFormData({
        check_in_date: res.check_in_date || '',
        check_out_date: res.check_out_date || '',
        adults: String(res.adults ?? 1),
        children: String(res.children ?? 0),
        special_requests: res.special_requests || '',
      });
    }
  }, [res]);

  const updateMutation = useMutation({
    mutationFn: (data: any) => reservationsApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      Alert.alert('Saved', 'Reservation updated.');
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert('Could not save', e?.message || 'Please try again.'),
  });

  const handleSubmit = () => {
    for (const check of [
      validators.dateFormat(formData.check_in_date, 'Check-in date'),
      validators.dateFormat(formData.check_out_date, 'Check-out date'),
      validators.dateRange(formData.check_in_date, formData.check_out_date),
      validators.range(parseInt(formData.adults, 10), 1, 10, 'Adults'),
      validators.range(parseInt(formData.children, 10) || 0, 0, 10, 'Children'),
    ]) {
      if (!check.isValid) {
        Alert.alert('Validation Error', check.error);
        return;
      }
    }
    const data: any = {
      adults: parseInt(formData.adults, 10),
      children: parseInt(formData.children, 10) || 0,
      special_requests: sanitizeInput.trim(formData.special_requests),
    };
    // Only send dates when they changed, so an unchanged booking isn't re-priced
    if (formData.check_in_date !== res.check_in_date) data.check_in_date = formData.check_in_date;
    if (formData.check_out_date !== res.check_out_date) data.check_out_date = formData.check_out_date;
    updateMutation.mutate(data);
  };

  if (isLoading) return <Loading message="Loading reservation..." />;
  if (error || !res) return <ErrorMessage error={error} message="Failed to load reservation" onRetry={refetch} />;

  const editable = ['PENDING', 'CONFIRMED'].includes(res.status);

  return (
    <ScrollView style={styles.container}>
      <View style={styles.section}>
        <Text variant="titleMedium">{guestName(res)}</Text>
        <Text variant="bodyMedium" style={styles.muted}>
          #{res.confirmation_number}{roomTypeName(res) ? ` · ${roomTypeName(res)}` : ''} · {res.status}
        </Text>
        {!editable && (
          <HelperText type="error" visible>
            Only pending or confirmed reservations can be edited.
          </HelperText>
        )}
      </View>

      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>Dates</Text>
        <TextInput
          label="Check-in Date (YYYY-MM-DD) *"
          value={formData.check_in_date}
          onChangeText={(text) => setFormData({ ...formData, check_in_date: text.trim() })}
          style={styles.input}
          mode="outlined"
          disabled={!editable}
        />
        <TextInput
          label="Check-out Date (YYYY-MM-DD) *"
          value={formData.check_out_date}
          onChangeText={(text) => setFormData({ ...formData, check_out_date: text.trim() })}
          style={[styles.input, styles.marginTop]}
          mode="outlined"
          disabled={!editable}
        />
        <HelperText type="info" visible>
          Changing dates re-checks availability and recalculates the price.
        </HelperText>
      </View>

      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>Guests</Text>
        <TextInput
          label="Adults *"
          value={formData.adults}
          onChangeText={(text) => setFormData({ ...formData, adults: text.replace(/[^0-9]/g, '') })}
          keyboardType="numeric"
          style={styles.input}
          mode="outlined"
          disabled={!editable}
        />
        <TextInput
          label="Children"
          value={formData.children}
          onChangeText={(text) => setFormData({ ...formData, children: text.replace(/[^0-9]/g, '') })}
          keyboardType="numeric"
          style={[styles.input, styles.marginTop]}
          mode="outlined"
          disabled={!editable}
        />
      </View>

      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>Special Requests</Text>
        <TextInput
          label="Special Requests"
          value={formData.special_requests}
          onChangeText={(text) => setFormData({ ...formData, special_requests: text })}
          multiline
          numberOfLines={4}
          style={styles.input}
          mode="outlined"
          disabled={!editable}
        />
      </View>

      <View style={styles.actions}>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={updateMutation.isPending}
          disabled={!editable || updateMutation.isPending}
        >
          Save Changes
        </Button>
        <Button mode="outlined" onPress={() => navigation.goBack()} style={styles.marginTop}>
          Cancel
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  section: { backgroundColor: 'white', padding: 16, marginBottom: 8 },
  sectionTitle: { marginBottom: 12 },
  muted: { color: '#666', marginTop: 4 },
  input: { backgroundColor: 'white' },
  marginTop: { marginTop: 12 },
  actions: { padding: 16 },
});
