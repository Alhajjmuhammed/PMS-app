import React, { useState, useEffect, useRef } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, TextInput, Button, Switch } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useMutation, useQueryClient, useQuery } from '@tanstack/react-query';
import { guestsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { GUEST_ID_PERMISSION, guestEditPayload } from '../../utils/guestId';
import { t } from '../../i18n';
import { differs, useTypedWork } from '../../hooks/useTypedWork';
import { C } from '../../theme';

export default function GuestEditScreen({ route, navigation }: any) {
  const { id } = route.params;
  const queryClient = useQueryClient();
  // ID type / number only with guests.documents: hidden and never sent otherwise
  // (the server ignores them from such users anyway).
  const { can } = usePermissions();
  const canSeeId = can(GUEST_ID_PERMISSION);

  const [formData, setFormData] = useState({
    first_name: '',
    last_name: '',
    email: '',
    phone: '',
    language: '',
    address: '',
    city: '',
    state: '',
    country: '',
    postal_code: '',
    id_type: '',
    id_number: '',
    nationality: '',
    vip_status: false,
    notes: '',
  });
  const loaded = useRef(formData);
  const saved = useTypedWork(differs(formData, loaded.current));

  const { data: guest, isLoading, error, refetch } = useQuery({
    queryKey: ['guests', id],
    queryFn: () => guestsApi.get(id),
  });

  useEffect(() => {
    // (read again in the background: what was typed meanwhile stays)
    if (guest?.data && !differs(formData, loaded.current)) {
      const g = guest.data;
      loaded.current = {
        first_name: g.first_name || '',
        last_name: g.last_name || '',
        email: g.email || '',
        phone: g.phone || '',
        language: g.language || '',
        address: g.address || '',
        city: g.city || '',
        state: g.state || '',
        country: g.country || '',
        postal_code: g.postal_code || '',
        id_type: g.id_type || '',
        id_number: g.id_number || '',
        nationality: g.nationality || '',
        vip_status: Number(g.vip_level) > 0,
        notes: g.notes || '',
      };
      setFormData(loaded.current);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [guest]);

  const updateMutation = useMutation({
    mutationFn: (data: any) => guestsApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['guests', id] });
      queryClient.invalidateQueries({ queryKey: ['guests'] });
      saved();
      navigation.goBack();
    },
    onError: (error: any) => {
      Alert.alert(t('Error'), error?.message || t('Failed to update guest'));
    },
  });

  const handleSubmit = () => {
    // The API stores VIP as a numeric level; the ID only goes with guests.documents
    updateMutation.mutate(guestEditPayload(formData, guest?.data?.vip_level, canSeeId));
  };

  if (isLoading) return <Loading message={t('Loading guest...')} />;
  // Never show (and save) an empty form when the guest could not be loaded
  if (error || !guest?.data) {
    return <ErrorMessage error={error} message={t('Failed to load guest')} onRetry={refetch} />;
  }

  return (
    <ScrollView style={styles.container}>
      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>{t('Personal Information')}</Text>
        
        <TextInput
          label={t('First Name *')}
          value={formData.first_name}
          onChangeText={(text) => setFormData({ ...formData, first_name: text })}
          style={styles.input}
          mode="outlined"
        />
        
        <TextInput
          label={t('Last Name *')}
          value={formData.last_name}
          onChangeText={(text) => setFormData({ ...formData, last_name: text })}
          style={styles.input}
          mode="outlined"
        />
        
        <TextInput
          label={t('Email')}
          value={formData.email}
          onChangeText={(text) => setFormData({ ...formData, email: text })}
          style={styles.input}
          mode="outlined"
          keyboardType="email-address"
          autoCapitalize="none"
        />
        
        <TextInput
          label={t('Phone *')}
          value={formData.phone}
          onChangeText={(text) => setFormData({ ...formData, phone: text })}
          style={styles.input}
          mode="outlined"
          keyboardType="phone-pad"
        />
        <Text variant="bodyMedium" style={styles.languageLabel}>{t('Language of the emails')}</Text>
        <Segments
          value={formData.language}
          onValueChange={(language) => setFormData({ ...formData, language })}
          buttons={[{ value: '', label: t('Hotel\'s choice') }, { value: 'en', label: 'English' }, { value: 'sw', label: 'Kiswahili' }]}
          style={styles.input}
        />

        <TextInput
          label={t('Nationality')}
          value={formData.nationality}
          onChangeText={(text) => setFormData({ ...formData, nationality: text })}
          style={styles.input}
          mode="outlined"
        />
      </View>

      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>{t('Address')}</Text>
        
        <TextInput
          label={t('Street Address')}
          value={formData.address}
          onChangeText={(text) => setFormData({ ...formData, address: text })}
          style={styles.input}
          mode="outlined"
          multiline
          numberOfLines={2}
        />
        
        <TextInput
          label={t('City')}
          value={formData.city}
          onChangeText={(text) => setFormData({ ...formData, city: text })}
          style={styles.input}
          mode="outlined"
        />
        
        <TextInput
          label={t('State/Province')}
          value={formData.state}
          onChangeText={(text) => setFormData({ ...formData, state: text })}
          style={styles.input}
          mode="outlined"
        />
        
        <TextInput
          label={t('Country')}
          value={formData.country}
          onChangeText={(text) => setFormData({ ...formData, country: text })}
          style={styles.input}
          mode="outlined"
        />
        
        <TextInput
          label={t('Postal Code')}
          value={formData.postal_code}
          onChangeText={(text) => setFormData({ ...formData, postal_code: text })}
          style={styles.input}
          mode="outlined"
        />
      </View>

      {canSeeId && <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>{t('Identification')}</Text>
        
        <TextInput
          label={t('ID Type')}
          value={formData.id_type}
          onChangeText={(text) => setFormData({ ...formData, id_type: text })}
          style={styles.input}
          mode="outlined"
          placeholder={t('e.g., Passport, National ID')}
        />
        
        <TextInput
          label={t('ID Number')}
          value={formData.id_number}
          onChangeText={(text) => setFormData({ ...formData, id_number: text })}
          style={styles.input}
          mode="outlined"
        />
      </View>}

      <View style={styles.section}>
        <Text variant="titleMedium" style={styles.sectionTitle}>{t('Additional Information')}</Text>
        
        <View style={styles.switchRow}>
          <Text variant="bodyLarge">{t('VIP Status')}</Text>
          <Switch
            value={formData.vip_status}
            onValueChange={(value) => setFormData({ ...formData, vip_status: value })}
          />
        </View>

        <TextInput
          label={t('Notes')}
          value={formData.notes}
          onChangeText={(text) => setFormData({ ...formData, notes: text })}
          style={styles.input}
          mode="outlined"
          multiline
          numberOfLines={4}
        />
      </View>

      <View style={styles.actions}>
        <Button
          mode="outlined"
          onPress={() => navigation.goBack()}
          style={styles.button}
        >
          {t('Cancel')}
        </Button>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={updateMutation.isPending}
          disabled={updateMutation.isPending || !formData.first_name || !formData.last_name || !formData.phone}
          style={styles.save}
        >
          {t('Save Changes')}
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  section: {
    backgroundColor: C.white,
    padding: 16,
    marginBottom: 8,
  },
  sectionTitle: {
    marginBottom: 16,
    fontWeight: 'bold',
  },
  languageLabel: {
    color: C.muted,
    marginBottom: 8,
  },
  input: {
    marginBottom: 12,
  },
  switchRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 12,
  },
  actions: {
    flexDirection: 'row',
    gap: 12,
    padding: 16,
    backgroundColor: C.white,
    marginBottom: 16,
  },
  button: {
    flex: 1,
  },
  // the longer word of the two
  save: {
    flex: 2,
  },
});
