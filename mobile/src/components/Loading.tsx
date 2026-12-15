import React from 'react';
import { View, ActivityIndicator, StyleSheet, Text } from 'react-native';
import { C } from '../theme';

interface LoadingProps {
  message?: string;
  size?: 'small' | 'large';
}

export const Loading: React.FC<LoadingProps> = ({ message, size = 'large' }) => {
  return (
    <View style={styles.container}>
      <ActivityIndicator size={size} color={C.brand} />
      {message && <Text style={styles.message}>{message}</Text>}
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: C.page,
  },
  message: {
    marginTop: 10,
    fontSize: 14,
    color: C.muted,
  },
});
