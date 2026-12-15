import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native';
import { t } from '../i18n';
import { C } from '../theme';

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
      <Text style={styles.title}>{forbidden ? t('No access') : t('Error')}</Text>
      <Text style={styles.message}>{forbidden ? (error?.message || message) : message}</Text>
      {onRetry && !forbidden && (
        <TouchableOpacity style={styles.button} onPress={onRetry}>
          <Text style={styles.buttonText}>{t('Retry')}</Text>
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
    backgroundColor: C.page,
  },
  title: {
    fontSize: 18,
    fontWeight: 'bold',
    color: C.err,
    marginBottom: 10,
  },
  message: {
    fontSize: 14,
    color: C.muted,
    textAlign: 'center',
    marginBottom: 20,
  },
  button: {
    backgroundColor: C.brand,
    paddingHorizontal: 30,
    paddingVertical: 12,
    borderRadius: 8,
  },
  buttonText: {
    color: C.white,
    fontSize: 16,
    fontWeight: '600',
  },
});
