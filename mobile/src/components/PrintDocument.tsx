/** Print or share one document of the server: the language of the paper, the paper where there is a choice, two buttons. */
import React, { useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Button, HelperText, Text } from 'react-native-paper';
import { FilterChips } from './FilterChips';
import { deliver, PrintError, type PrintJob } from '../utils/printing';
import { LANGUAGES, getLanguage, msg, t, type Language } from '../i18n';
import { C } from '../theme';

export type Paper = 'a4' | '80mm' | '58mm';
const PAPERS: { value: Paper; label: string }[] = [
  { value: 'a4', label: msg('A4') }, { value: '80mm', label: msg('80 mm receipt') }, { value: '58mm', label: msg('58 mm receipt') },
];
/** The paper chosen last, until the app is closed. */
let lastPaper: Paper = 'a4';

interface Props {
  /** Asks the server for the PDF. */
  load: (lang: Language, paper: Paper) => Promise<any>;
  /** The server can make it for receipt printers too. */
  papers?: boolean;
  note?: string;
}

export function PrintDocument({ load, papers, note }: Props) {
  // The guest's language: starts with the one the user works in
  const [lang, setLang] = useState<Language>(getLanguage);
  const [paper, setPaper] = useState<Paper>(lastPaper);
  const [busy, setBusy] = useState<PrintJob | null>(null);
  const [problem, setProblem] = useState('');
  const working = useRef(false);

  const go = async (job: PrintJob) => {
    if (working.current) return;      // a second tap before the button is off
    working.current = true;
    setBusy(job);
    setProblem('');
    try {
      await deliver(job, await load(lang, paper));
    } catch (error: any) {
      // messages of the server and "no connection" are already in the user's language (services/api.ts)
      setProblem(error instanceof PrintError ? t(error.message) : error?.statusCode || error?.code ? error.message : t('The document could not be printed. Try again.'));
    } finally {
      working.current = false;
      setBusy(null);
    }
  };
  const choosePaper = (next: Paper) => { lastPaper = next; setPaper(next); };

  return (
    <View>
      <Text variant="bodySmall" style={styles.label}>{t('Language of the document')}</Text>
      <View style={styles.chips}><FilterChips value={lang} onChange={setLang} options={LANGUAGES.map((l) => ({ value: l.code, label: l.name }))} /></View>
      {papers && (
        <>
          <Text variant="bodySmall" style={styles.label}>{t('Paper')}</Text>
          <View style={styles.chips}><FilterChips value={paper} onChange={choosePaper} options={PAPERS.map((p) => ({ ...p, label: t(p.label) }))} /></View>
        </>
      )}
      <View style={styles.buttons}>
        <Button mode="contained" icon="printer" onPress={() => go('print')} loading={busy === 'print'} disabled={!!busy} style={styles.button}>{t('Print')}</Button>
        <Button mode="outlined" icon="share-variant" onPress={() => go('share')} loading={busy === 'share'} disabled={!!busy} style={styles.button}>{t('Share PDF')}</Button>
      </View>
      {!!problem && <HelperText type="error" visible accessibilityLiveRegion="polite" style={styles.help}>{problem}</HelperText>}
      {!!note && <Text variant="bodySmall" style={styles.label}>{note}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  label: { color: C.muted, marginBottom: 6 },
  chips: { marginHorizontal: -16 },      // FilterChips keeps the screen's margin itself
  buttons: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  button: { flexGrow: 1 },
  help: { paddingHorizontal: 0 },
});
