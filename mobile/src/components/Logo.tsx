import React from 'react';
import { Image } from 'react-native';

/** The Easyfix logo with its name (480 x 152). */
export function Logo({ width = 180 }: { width?: number }) {
  return (
    <Image
      source={require('../../assets/logo.png')}
      style={{ width, height: (width * 152) / 480 }}
      resizeMode="contain"
      accessibilityLabel="Easyfix"
    />
  );
}
