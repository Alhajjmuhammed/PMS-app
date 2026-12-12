import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { TextInput, Button, SegmentedButtons, Text } from 'react-native-paper';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { maintenanceApi } from '../../services/api';
import { findRoomByNumber, loadRoomChoices } from '../../services/roomChoices';
import { useNavigation } from '@react-navigation/native';
import { validators, sanitizeInput } from '../../utils/validation';
import { usePermissions } from '../../hooks/usePermissions';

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
      throw new Error(`Room ${number} was not found`);
    }
    return room.id;
  };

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
      queryClient.invalidateQueries({ queryKey: ['maintenanceRequests'] });
      Alert.alert('Success', 'Maintenance request created!', [
        {
          text: 'OK',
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
      Alert.alert('Error', error?.message || error?.response?.data?.error || 'Failed to create request');
    },
  });

  const handleSubmit = () => {
    // Validate title
    const titleValidation = validators.required(title, 'Title');
    if (!titleValidation.isValid) {
      Alert.alert('Validation Error', titleValidation.error);
      return;
    }

    const titleLengthValidation = validators.minLength(title, 5, 'Title');
    if (!titleLengthValidation.isValid) {
      Alert.alert('Validation Error', titleLengthValidation.error);
      return;
    }

    // Validate description
    const descValidation = validators.required(description, 'Description');
    if (!descValidation.isValid) {
      Alert.alert('Validation Error', descValidation.error);
      return;
    }

    const descLengthValidation = validators.minLength(description, 10, 'Description');
    if (!descLengthValidation.isValid) {
      Alert.alert('Validation Error', descLengthValidation.error);
      return;
    }

    // Validate location or room number
    if (!location.trim() && !roomNumber.trim()) {
      Alert.alert('Validation Error', 'Please enter a location or room number');
      return;
    }

    createMutation.mutate();
  };

  return (
    <ScrollView style={styles.container}>
      <View style={styles.form}>
        <TextInput
          mode="outlined"
          label="Title *"
          value={title}
          onChangeText={setTitle}
          style={styles.input}
          placeholder="Brief description of the issue"
        />

        <TextInput
          mode="outlined"
          label="Room Number"
          value={roomNumber}
          onChangeText={setRoomNumber}
          style={styles.input}
          placeholder="e.g., 101"
          keyboardType="number-pad"
        />
        {roomChoices?.source === 'none' && (
          <Text variant="bodySmall" style={styles.note}>
            The room list is not available to you: the room number is sent as the location text.
          </Text>
        )}

        <TextInput
          mode="outlined"
          label="Location (if not a room)"
          value={location}
          onChangeText={setLocation}
          style={styles.input}
          placeholder="e.g., Lobby, Pool Area"
          disabled={!!roomNumber}
        />

        <Text variant="labelLarge" style={styles.label}>Category</Text>
        <SegmentedButtons
          value={category}
          onValueChange={setCategory}
          buttons={[
            { value: 'PLUMBING', label: 'Plumb' },
            { value: 'ELECTRICAL', label: 'Elec' },
            { value: 'HVAC', label: 'HVAC' },
            { value: 'GENERAL', label: 'General' },
          ]}
          style={styles.segments}
        />

        <Text variant="labelLarge" style={styles.label}>Priority</Text>
        <SegmentedButtons
          value={priority}
          onValueChange={setPriority}
          buttons={[
            { value: 'LOW', label: 'Low' },
            { value: 'MEDIUM', label: 'Medium' },
            { value: 'HIGH', label: 'High' },
            { value: 'EMERGENCY', label: 'Urgent' },
          ]}
          style={styles.segments}
        />

        <TextInput
          mode="outlined"
          label="Description *"
          value={description}
          onChangeText={setDescription}
          style={styles.input}
          multiline
          numberOfLines={5}
          placeholder="Detailed description of the issue..."
        />

        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={createMutation.isPending}
          disabled={createMutation.isPending}
          style={styles.button}
        >
          Create Request
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  note: {
    color: '#8a6d00',
    marginTop: -8,
    marginBottom: 12,
  },
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  form: {
    padding: 16,
  },
  input: {
    marginBottom: 16,
    backgroundColor: '#fff',
  },
  label: {
    marginBottom: 8,
    color: '#666',
  },
  segments: {
    marginBottom: 16,
  },
  button: {
    marginTop: 16,
    paddingVertical: 8,
  },
});
