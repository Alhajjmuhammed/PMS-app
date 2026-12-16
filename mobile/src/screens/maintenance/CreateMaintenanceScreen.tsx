import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { TextInput, Button, SegmentedButtons, Text } from 'react-native-paper';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { maintenanceApi } from '../../services/api';
import { findRoomByNumber, loadRoomChoices } from '../../services/roomChoices';
import { useNavigation } from '@react-navigation/native';
import { validators, sanitizeInput } from '../../utils/validation';
import { usePermissions } from '../../hooks/usePermissions';
import { msg, t } from '../../i18n';
import { useTypedWork } from '../../hooks/useTypedWork';
import { C } from '../../theme';

export default function CreateMaintenanceScreen() {
  const navigation = useNavigation();
  const queryClient = useQueryClient();
  const { can } = usePermissions();

  const [title, setTitle] = React.useState('');
  const [description, setDescription] = React.useState('');
  const [location, setLocation] = React.useState('');
  const [roomNumber, setRoomNumber] = React.useState('');
  const [category, setCategory] = React.useState('GENERAL');
  const [priority, setPriority] = React.useState('MEDIUM');
  const saved = useTypedWork([title, description, location, roomNumber].some((text) => text.trim() !== ''));

  // Rooms from /rooms/choices/ (no rooms.view needed; older server: /rooms/ with
  // rooms.view). Without a list the room number is kept as free-text location.
  const canReadRooms = can('rooms.view');
  const { data: roomChoices } = useQuery({
    queryKey: ['roomChoices', canReadRooms],
    queryFn: () => loadRoomChoices(canReadRooms),
  });
  const haveRoomList = roomChoices?.source !== undefined && roomChoices.source !== 'none';

  // The backend expects the room's id, not its number
  const resolveRoomId = (number: string): number | null => {
    if (!haveRoomList) return null;
    const room = findRoomByNumber(roomChoices!.rooms, number);
    if (!room) {
      throw new Error(t('Room {number} was not found', { number }));
    }
    return room.id;
  };

  const sending = React.useRef(false);   // a second tap before the button is disabled
  const createMutation = useMutation({
    mutationFn: async () => {
      const number = roomNumber.trim();
      // Without a room list the number only goes into the location text
      const roomId = number ? resolveRoomId(number) : null;
      return maintenanceApi.createRequest({
        title: sanitizeInput.trim(title),
        description: sanitizeInput.trim(description),
        location: number ? `Room ${number}` : sanitizeInput.trim(location),
        room: roomId,
        request_type: category,
        priority,
      });
    },
    onSuccess: () => {
      saved();
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequests'] });
      Alert.alert(t('Success'), t('Maintenance request created!'), [
        {
          text: t('OK'),
          onPress: () => {
            // Report-only users start on this screen: there is nowhere to go back to
            if (navigation.canGoBack()) {
              navigation.goBack();
            } else {
              setTitle('');
              setDescription('');
              setLocation('');
              setRoomNumber('');
              setCategory('GENERAL');
              setPriority('MEDIUM');
            }
          },
        },
      ]);
    },
    onError: (error: any) => {
      Alert.alert(t('Error'), error?.message || error?.response?.data?.error || t('Failed to create request'));
    },
    onSettled: () => { sending.current = false; },
  });

  const handleSubmit = () => {
    // Validate title
    const titleValidation = validators.required(title, msg('Title'));
    if (!titleValidation.isValid) {
      Alert.alert(t('Validation Error'), titleValidation.error);
      return;
    }

    const titleLengthValidation = validators.minLength(title, 5, msg('Title'));
    if (!titleLengthValidation.isValid) {
      Alert.alert(t('Validation Error'), titleLengthValidation.error);
      return;
    }

    // Validate description
    const descValidation = validators.required(description, msg('Description'));
    if (!descValidation.isValid) {
      Alert.alert(t('Validation Error'), descValidation.error);
      return;
    }

    const descLengthValidation = validators.minLength(description, 10, msg('Description'));
    if (!descLengthValidation.isValid) {
      Alert.alert(t('Validation Error'), descLengthValidation.error);
      return;
    }

    // Validate location or room number
    if (!location.trim() && !roomNumber.trim()) {
      Alert.alert(t('Validation Error'), t('Please enter a location or room number'));
      return;
    }

    if (sending.current) return;
    sending.current = true;
    createMutation.mutate();
  };

  return (
    <ScrollView style={styles.container}>
      <View style={styles.form}>
        <TextInput
          mode="outlined"
          label={t('Title *')}
          value={title}
          onChangeText={setTitle}
          style={styles.input}
          placeholder={t('Brief description of the issue')}
        />

        <TextInput
          mode="outlined"
          label={t('Room Number')}
          value={roomNumber}
          onChangeText={setRoomNumber}
          style={styles.input}
          placeholder={t('e.g. {example}', { example: '101' })}
          keyboardType="number-pad"
        />
        {roomChoices?.source === 'none' && (
          <Text variant="bodySmall" style={styles.note}>
            {t('The room list is not available to you: the room number is sent as the location text.')}
          </Text>
        )}

        <TextInput
          mode="outlined"
          label={t('Location (if not a room)')}
          value={location}
          onChangeText={setLocation}
          style={styles.input}
          placeholder={t('e.g., Lobby, Pool Area')}
          disabled={!!roomNumber}
        />

        <Text variant="labelLarge" style={styles.label}>{t('Category')}</Text>
        <SegmentedButtons
          value={category}
          onValueChange={setCategory}
          buttons={[
            { value: 'PLUMBING', label: t('Plumb') },
            { value: 'ELECTRICAL', label: t('Elec') },
            { value: 'HVAC', label: 'HVAC' },
            { value: 'GENERAL', label: t('General') },
          ].map((b) => ({ ...b, labelStyle: styles.segmentLabel }))}
          style={styles.segments}
        />

        <Text variant="labelLarge" style={styles.label}>{t('Priority')}</Text>
        <SegmentedButtons
          value={priority}
          onValueChange={setPriority}
          buttons={[
            { value: 'LOW', label: t('Low') },
            { value: 'MEDIUM', label: t('Medium') },
            { value: 'HIGH', label: t('High') },
            { value: 'EMERGENCY', label: t('Urgent') },
          ].map((b) => ({ ...b, labelStyle: styles.segmentLabel }))}
          style={styles.segments}
        />

        <TextInput
          mode="outlined"
          label={t('Description *')}
          value={description}
          onChangeText={setDescription}
          style={styles.input}
          multiline
          numberOfLines={5}
          placeholder={t('Detailed description of the issue...')}
        />

        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={createMutation.isPending}
          disabled={createMutation.isPending}
          style={styles.button}
        >
          {t('Create Request')}
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  note: {
    color: C.warn,
    marginTop: -8,
    marginBottom: 12,
  },
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  form: {
    padding: 16,
  },
  input: {
    marginBottom: 16,
    backgroundColor: C.white,
  },
  label: {
    marginBottom: 8,
    color: C.muted,
  },
  segments: {
    marginBottom: 16,
  },
  button: {
    marginTop: 16,
    paddingVertical: 8,
  },
  // room for the longer Swahili words on a narrow phone
  segmentLabel: {
    fontSize: 13,
    marginHorizontal: -8,
  },
});
