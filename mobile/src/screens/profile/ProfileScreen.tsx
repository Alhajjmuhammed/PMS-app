import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, Divider, Avatar, List, Portal, Dialog, TextInput, HelperText } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useNavigation } from '@react-navigation/native';
import { useAuth } from '../../contexts/AuthContext';
import { accountApi } from '../../services/apiServices';
import { usePermissions } from '../../hooks/usePermissions';
import { LANGUAGES, getLanguage, msg, t } from '../../i18n';
import { C } from '../../theme';

export default function ProfileScreen() {
  const { user, logout, refreshUser } = useAuth();
  const { isSystemAdmin, canAccessScreen } = usePermissions();
  // A custom role is shown by its own name (identity only, never for decisions)
  const roleLabel = (u: typeof user) =>
    t(u?.custom_role?.name || (u?.is_system_admin ? msg('System Admin') : getRoleLabel(u?.role || '')));
  const propertyLabel = user?.acting_property?.name || user?.assigned_property?.name
    || (isSystemAdmin ? t('No property chosen') : t('None'));
  const navigation = useNavigation<any>();
  const [pwOpen, setPwOpen] = useState(false);
  const [pw, setPw] = useState({ old_password: '', new_password: '', confirm_password: '' });
  const [pwError, setPwError] = useState('');
  const [pwSaving, setPwSaving] = useState(false);

  const changeLanguage = async (language: string) => {
    if (language === getLanguage()) return;
    try {
      await accountApi.setLanguage(language);
      await refreshUser();   // draws the app again in the new language
    } catch (e: any) {
      Alert.alert(t('Error'), e?.message || t('Please try again.'));
    }
  };

  const closePw = () => {
    setPwOpen(false);
    setPw({ old_password: '', new_password: '', confirm_password: '' });
    setPwError('');
  };

  const changePassword = async () => {
    if (!pw.old_password || !pw.new_password) {
      setPwError(t('Fill in all fields.'));
      return;
    }
    if (pw.new_password.length < 8) {
      setPwError(t('The new password must be at least 8 characters.'));
      return;
    }
    if (pw.new_password !== pw.confirm_password) {
      setPwError(t('The new passwords do not match.'));
      return;
    }
    setPwSaving(true);
    try {
      await accountApi.changePassword(pw);
      closePw();
      // The server signs this device out after a password change
      Alert.alert(t('Password changed'), t('Please log in with your new password.'));
      await logout();
    } catch (e: any) {
      setPwError(e?.message || t('Could not change the password.'));
    } finally {
      setPwSaving(false);
    }
  };

  const handleLogout = () => {
    Alert.alert(t('Sign out'), t('Are you sure you want to logout?'), [
      { text: t('Cancel'), style: 'cancel' },
      { text: t('Sign out'), style: 'destructive', onPress: logout },
    ]);
  };

  const getRoleLabel = (role: string) => {
    const roles: { [key: string]: string } = {
      ADMIN: msg('Owner (Admin)'),
      MANAGER: msg('Manager'),
      FRONT_DESK: msg('Front Desk'),
      HOUSEKEEPING: msg('Housekeeping'),
      MAINTENANCE: msg('Maintenance'),
      ACCOUNTANT: msg('Accountant'),
      POS_STAFF: msg('POS Staff'),
      GUEST: msg('Guest'),
    };
    return roles[role] || role;
  };

  const getInitials = () => {
    if (user?.first_name && user?.last_name) {
      return `${user.first_name[0]}${user.last_name[0]}`.toUpperCase();
    }
    return user?.email?.[0]?.toUpperCase() || '?';
  };

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.profileCard}>
        <Card.Content style={styles.profileContent}>
          <Avatar.Text
            size={80}
            label={getInitials()}
            style={styles.avatar}
          />
          <Text variant="headlineSmall" style={styles.name}>
            {user?.first_name} {user?.last_name}
          </Text>
          <Text variant="bodyMedium" style={styles.email}>
            {user?.email}
          </Text>
          <View style={styles.roleChip}>
            <Text style={styles.roleText}>
              {roleLabel(user)}
            </Text>
          </View>
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Content>
          <List.Section>
            <List.Subheader>{t('Account Information')}</List.Subheader>
            
            <List.Item
              title={t('Email')}
              description={user?.email}
              left={props => <List.Icon {...props} icon="email" />}
            />
            
            <Divider />
            
            <List.Item
              title={t('Role')}
              description={roleLabel(user)}
              left={props => <List.Icon {...props} icon="badge-account" />}
            />
            
            <Divider />
            
            <List.Item
              title={t('Property')}
              description={propertyLabel}
              left={props => <List.Icon {...props} icon="office-building" />}
              right={isSystemAdmin && canAccessScreen('PropertyList')
                ? (props => <List.Icon {...props} icon="chevron-right" />) : undefined}
              onPress={isSystemAdmin && canAccessScreen('PropertyList')
                ? () => navigation.navigate('Properties', { screen: 'PropertyList' }) : undefined}
            />
          </List.Section>
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Content>
          <List.Section>
            <List.Subheader>{t('Settings')}</List.Subheader>

            <List.Item title={t('Language')} left={props => <List.Icon {...props} icon="translate" />} />
            <Segments
              value={getLanguage()}
              onValueChange={changeLanguage}
              buttons={LANGUAGES.map(({ code, name }) => ({ value: code, label: name }))}
              style={styles.language}
            />

            <Divider />

            <List.Item
              title={t('Notifications')}
              description={t('View your notifications')}
              left={props => <List.Icon {...props} icon="bell" />}
              right={props => <List.Icon {...props} icon="chevron-right" />}
              onPress={() => navigation.navigate('Notifications')}
            />

            <Divider />

            <List.Item
              title={t('Notification preferences')}
              description={t('What you want to be told about')}
              left={props => <List.Icon {...props} icon="bell-cog" />}
              right={props => <List.Icon {...props} icon="chevron-right" />}
              onPress={() => navigation.navigate('Notifications', { screen: 'NotificationPreferences', initial: false })}
            />
            
            <Divider />
            
            <List.Item
              title={t('Change Password')}
              description={t('Update your password')}
              left={props => <List.Icon {...props} icon="lock" />}
              right={props => <List.Icon {...props} icon="chevron-right" />}
              onPress={() => setPwOpen(true)}
            />
          </List.Section>
        </Card.Content>
      </Card>

      <View style={styles.logoutContainer}>
        <Button
          mode="outlined"
          onPress={handleLogout}
          icon="logout"
          style={styles.logoutButton}
          textColor={C.err}
        >
          {t('Sign out')}
        </Button>
      </View>

      <Text variant="bodySmall" style={styles.version}>
        Hotel PMS Mobile v1.0.0
      </Text>
      <Portal>
        <Dialog visible={pwOpen} onDismiss={closePw}>
          <Dialog.Title>{t('Change Password')}</Dialog.Title>
          <Dialog.Content>
            <TextInput label={t('Current password')} secureTextEntry mode="outlined" value={pw.old_password}
              onChangeText={(text) => setPw({ ...pw, old_password: text })} style={styles.pwInput} />
            <TextInput label={t('New password')} secureTextEntry mode="outlined" value={pw.new_password}
              onChangeText={(text) => setPw({ ...pw, new_password: text })} style={styles.pwInput} />
            <TextInput label={t('Confirm new password')} secureTextEntry mode="outlined" value={pw.confirm_password}
              onChangeText={(text) => setPw({ ...pw, confirm_password: text })} style={styles.pwInput} />
            {!!pwError && <HelperText type="error" visible>{pwError}</HelperText>}
          </Dialog.Content>
          <Dialog.Actions>
            <Button onPress={closePw} disabled={pwSaving}>{t('Cancel')}</Button>
            <Button onPress={changePassword} loading={pwSaving} disabled={pwSaving}>{t('Save')}</Button>
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  pwInput: {
    marginBottom: 8,
  },
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  profileCard: {
    margin: 16,
  },
  profileContent: {
    alignItems: 'center',
    paddingVertical: 24,
  },
  avatar: {
    backgroundColor: C.brand,
  },
  name: {
    marginTop: 16,
    fontWeight: 'bold',
  },
  email: {
    color: C.muted,
    marginTop: 4,
  },
  roleChip: {
    backgroundColor: C.brand100,
    paddingHorizontal: 16,
    paddingVertical: 6,
    borderRadius: 16,
    marginTop: 12,
  },
  roleText: {
    color: C.brand800,
    fontWeight: '500',
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  logoutContainer: {
    padding: 16,
  },
  logoutButton: {
    borderColor: C.err,
  },
  language: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  version: {
    textAlign: 'center',
    color: C.muted,
    marginBottom: 24,
  },
});
