/**
 * Going back from a form with something typed in it asks first (the header arrow, the back
 * button of the phone, the swipe and "Cancel").
 *
 *   const saved = useTypedWork(dirty);
 *   onSuccess: () => { saved(); navigation.goBack(); }
 */
import { useCallback, useRef } from 'react';
import { Alert, Platform } from 'react-native';
import { UNSTABLE_usePreventRemove as usePreventRemove, useNavigation } from '@react-navigation/native';
import { t } from '../i18n';

export function useTypedWork(dirty: boolean): () => void {
  const navigation = useNavigation();
  const done = useRef(false);
  usePreventRemove(dirty, ({ data }) => {
    const leave = () => navigation.dispatch(data.action);
    // (react-native-web has no Alert: a browser preview would be stuck on the form)
    if (done.current || Platform.OS === 'web') {
      leave();
      return;
    }
    Alert.alert(t('Leave without saving?'), t('What you typed is not saved yet.'), [
      { text: t('Keep editing'), style: 'cancel' },
      { text: t('Leave'), style: 'destructive', onPress: leave },
    ]);
  });
  return useCallback(() => { done.current = true; }, []);
}

export const differs = (a: unknown, b: unknown) => JSON.stringify(a) !== JSON.stringify(b);
