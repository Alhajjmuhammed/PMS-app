import { tCode } from './i18n';

/** The beds offered by the room type forms. The list page takes any text ("King + 2 Single"). */
export const BED_TYPES = ['single', 'double', 'queen', 'king', 'twin', 'suite'];

/** One of ours in the user's language, anything else as it was typed. */
export const bedText = (bed: string | null | undefined): string => (!bed ? '—' : BED_TYPES.includes(bed.toLowerCase()) ? tCode(bed) : bed);

/** Choices of a form that edits `bed`: what is stored stays visible and choosable. */
export const bedChoices = (bed: string): string[] => (bed ? [bed, ...BED_TYPES.filter((b) => b !== bed.toLowerCase())] : BED_TYPES);
