import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native';

interface ErrorMessageProps {
  message: string;
  /** The failed request's error: a 403 shows the server's message instead. */
  error?: any;
  onRetry?: () => void;
}

const isForbiddenError = (error: any) => (error?.statusCode ?? error?.response?.status) === 403;

export const ErrorMessage: React.FC<ErrorMessageProps> = ({ message, error, onRetry }) => {
  const forbidden = isForbiddenError(error);
  return (
    <View style={styles.container}>
      <Text style={styles.title}>{forbidden ? 'No access' : 'Error'}</Text>
      <Text style={styles.message}>{forbidden ? (error?.message || message) : message}</Text>
      {onRetry && !forbidden && (
        <TouchableOpacity style={styles.button} onPress={onRetry}>
          <Text style={styles.buttonText}>Retry</Text>
        </TouchableOpacity>
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
    backgroundColor: '#fff',
  },
  title: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#d32f2f',
    marginBottom: 10,
  },
  message: {
    fontSize: 14,
    color: '#666',
    textAlign: 'center',
    marginBottom: 20,
  },
  button: {
    backgroundColor: '#007AFF',
    paddingHorizontal: 30,
    paddingVertical: 12,
    borderRadius: 8,
  },
  buttonText: {
    color: '#fff',
    fontSize: 16,
    fontWeight: '600',
  },
});
