import React, { useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, TextInput, Button, Card } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { guestsApi } from '../../services/apiServices';
import { validators, sanitizeInput } from '../../utils/validation';
import { usePermissions } from '../../hooks/usePermissions';
import { GUEST_ID_PERMISSION, withoutGuestIdUnlessAllowed } from '../../utils/guestId';
import { msg, t } from '../../i18n';
import { useTypedWork } from '../../hooks/useTypedWork';
import { C } from '../../theme';

export default function CreateGuestScreen({ navigation }: any) {
  const queryClient = useQueryClient();
  // ID type / number only with guests.documents: hidden and never sent otherwise
  const { can } = usePermissions();
  const canSeeId = can(GUEST_ID_PERMISSION);
  const [formData, setFormData] = useState({
    first_name: '',
    last_name: '',
    email: '',
    phone: '',
    language: '',
    date_of_birth: '',
    gender: '',
    nationality: '',
    id_type: '',
    id_number: '',
    address: '',
    city: '',
    state: '',
    country: '',
    postal_code: '',
  });
  const saved = useTypedWork(Object.values(formData).some((value) => value.trim() !== ''));

  const sending = useRef(false);   // a second tap before the button is disabled
  const createMutation = useMutation({
    mutationFn: (data: any) => {
      const payload: any = {
        ...withoutGuestIdUnlessAllowed(data, canSeeId),
        first_name: sanitizeInput.trim(data.first_name),
        last_name: sanitizeInput.trim(data.last_name),
        email: sanitizeInput.toLowerCase(data.email),
        phone: sanitizeInput.trim(data.phone),
      };
      // Blank dates are rejected by the API; leave them out instead
      if (!payload.date_of_birth) delete payload.date_of_birth;
      return guestsApi.create(payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['guests'] });
      Alert.alert(t('Success'), t('Guest created successfully'));
      saved();
      navigation.goBack();
    },
    onError: (error: any) => {
      const body = error?.response?.data;
      const fieldErrors =
        body && typeof body === 'object' && !body.error && !body.detail
          ? Object.entries(body)
              .map(([field, msgs]) => `${field}: ${Array.isArray(msgs) ? msgs.join(' ') : String(msgs)}`)
              .join('\n')
          : '';
      Alert.alert(t('Error'), fieldErrors || error?.message || t('Failed to create guest'));
    },
    onSettled: () => { sending.current = false; },
  });

  const handleSubmit = () => {
    // Validate first name
    const firstNameValidation = validators.required(formData.first_name, msg('First name'));
    if (!firstNameValidation.isValid) {
      Alert.alert(t('Validation Error'), firstNameValidation.error);
      return;
    }

    // Validate last name
    const lastNameValidation = validators.required(formData.last_name, msg('Last name'));
    if (!lastNameValidation.isValid) {
      Alert.alert(t('Validation Error'), lastNameValidation.error);
      return;
    }

    // Validate email
    const emailValidation = validators.email(formData.email);
    if (!emailValidation.isValid) {
      Alert.alert(t('Validation Error'), emailValidation.error);
      return;
    }

    // Validate phone if provided
    if (formData.phone) {
      const phoneValidation = validators.phone(formData.phone);
      if (!phoneValidation.isValid) {
        Alert.alert(t('Validation Error'), phoneValidation.error);
        return;
      }
    }

    // Validate date of birth if provided
    if (formData.date_of_birth) {
      const dobValidation = validators.dateFormat(formData.date_of_birth, msg('Date of birth'));
      if (!dobValidation.isValid) {
        Alert.alert(t('Validation Error'), dobValidation.error);
        return;
      }
    }

    // Validate ID number if provided
    if (canSeeId && formData.id_number) {
      const idValidation = validators.idNumber(formData.id_number, msg('ID number'));
      if (!idValidation.isValid) {
        Alert.alert(t('Validation Error'), idValidation.error);
        return;
      }
    }

    if (sending.current) return;
    sending.current = true;
    createMutation.mutate(formData);
  };

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Title title={t('Personal Information')} />
        <Card.Content>
          <TextInput
            label={t('First Name *')}
            value={formData.first_name}
            onChangeText={(text) => setFormData({ ...formData, first_name: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Last Name *')}
            value={formData.last_name}
            onChangeText={(text) => setFormData({ ...formData, last_name: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Date of Birth (YYYY-MM-DD)')}
            value={formData.date_of_birth}
            onChangeText={(text) => setFormData({ ...formData, date_of_birth: text })}
            placeholder="1990-01-15"
            mode="outlined"
            style={styles.input}
          />
          
          <Text variant="labelMedium" style={styles.label}>{t('Gender')}</Text>
          <Segments
            value={formData.gender}
            onValueChange={(value) => setFormData({ ...formData, gender: value })}
            buttons={[
              { value: 'M', label: t('Male') },
              { value: 'F', label: t('Female') },
              { value: 'O', label: t('Other') },
            ]}
            style={styles.segmented}
          />
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Contact Information')} />
        <Card.Content>
          <TextInput
            label={t('Email *')}
            value={formData.email}
            onChangeText={(text) => setFormData({ ...formData, email: text })}
            keyboardType="email-address"
            autoCapitalize="none"
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Phone')}
            value={formData.phone}
            onChangeText={(text) => setFormData({ ...formData, phone: text })}
            keyboardType="phone-pad"
            mode="outlined"
            style={styles.input}
          />
          <Text variant="bodyMedium" style={styles.languageLabel}>{t('Language of the emails')}</Text>
          <Segments
            value={formData.language}
            onValueChange={(language) => setFormData({ ...formData, language })}
            buttons={[{ value: '', label: t('Hotel\'s choice') }, { value: 'en', label: 'English' }, { value: 'sw', label: 'Kiswahili' }]}
            style={styles.input}
          />
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Address')} />
        <Card.Content>
          <TextInput
            label={t('Street Address')}
            value={formData.address}
            onChangeText={(text) => setFormData({ ...formData, address: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('City')}
            value={formData.city}
            onChangeText={(text) => setFormData({ ...formData, city: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('State/Province')}
            value={formData.state}
            onChangeText={(text) => setFormData({ ...formData, state: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Country')}
            value={formData.country}
            onChangeText={(text) => setFormData({ ...formData, country: text })}
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Postal Code')}
            value={formData.postal_code}
            onChangeText={(text) => setFormData({ ...formData, postal_code: text })}
            mode="outlined"
            style={styles.input}
          />
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={canSeeId ? t('Identification') : t('Nationality')} />
        <Card.Content>
          {canSeeId && <TextInput
            label={t('ID Type')}
            value={formData.id_type}
            onChangeText={(text) => setFormData({ ...formData, id_type: text })}
            placeholder={t('Passport, ID Card, Driver License')}
            mode="outlined"
            style={styles.input}
          />}
          {canSeeId && <TextInput
            label={t('ID Number')}
            value={formData.id_number}
            onChangeText={(text) => setFormData({ ...formData, id_number: text })}
            mode="outlined"
            style={styles.input}
          />}
          <TextInput
            label={t('Nationality')}
            value={formData.nationality}
            onChangeText={(text) => setFormData({ ...formData, nationality: text })}
            mode="outlined"
            style={styles.input}
          />
        </Card.Content>
      </Card>

      <View style={styles.actions}>
        <Button 
          mode="contained" 
          onPress={handleSubmit}
          loading={createMutation.isPending}
          disabled={createMutation.isPending}
          style={styles.submitButton}
        >
          {t('Create Guest')}
        </Button>
        <Button 
          mode="outlined" 
          onPress={() => navigation.goBack()}
          style={styles.cancelButton}
        >
          {t('Cancel')}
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
  card: {
    margin: 16,
    marginBottom: 8,
  },
  languageLabel: {
    color: C.muted,
    marginBottom: 8,
  },
  input: {
    marginBottom: 12,
  },
  label: {
    marginBottom: 8,
    marginTop: 8,
  },
  segmented: {
    marginBottom: 12,
  },
  actions: {
    padding: 16,
    gap: 12,
    marginBottom: 24,
  },
  submitButton: {
    marginVertical: 4,
  },
  cancelButton: {
    marginVertical: 4,
  },
});
