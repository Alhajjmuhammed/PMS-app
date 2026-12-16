/**
 * Rooms for pickers (new housekeeping task, maintenance report).
 *
 * GET /api/v1/rooms/choices/ answers [{id, room_number, floor, room_type}] to
 * everybody who may create tasks / report problems, without rooms.view. An older
 * server has no such endpoint (404): then the full room list is read, but only
 * by users with rooms.view. Otherwise no list: the form explains that and the
 * maintenance form falls back to a free-text location.
 */
import api from './api';
import { t } from './i18n';

export interface RoomChoice {
  id: number;
  room_number: string;
  floor?: number | string | null;
  room_type?: any;
}

export type RoomChoicesSource = 'choices' | 'rooms' | 'none';

export interface RoomChoicesResult {
  rooms: RoomChoice[];
  source: RoomChoicesSource;
}

export const ROOM_CHOICES_URL = '/api/v1/rooms/choices/';

function listOf(data: any): any[] {
  const d = data?.results ?? data;
  return Array.isArray(d) ? d : [];
}

function normalise(rows: any[]): RoomChoice[] {
  return rows
    .filter((r) => r && r.id != null)
    .map((r) => ({ id: r.id, room_number: String(r.room_number ?? r.number ?? r.id), floor: r.floor, room_type: r.room_type }));
}

export async function loadRoomChoices(canReadRooms: boolean): Promise<RoomChoicesResult> {
  try {
    const r = await api.get(ROOM_CHOICES_URL, { quiet: true });
    return { rooms: normalise(listOf(r.data)), source: 'choices' };
  } catch (err: any) {
    const status = err?.response?.status;
    if (status !== 404 && status !== 405) return { rooms: [], source: 'none' };
  }
  if (!canReadRooms) return { rooms: [], source: 'none' };
  try {
    const r = await api.get('/api/v1/rooms/', { quiet: true });
    return { rooms: normalise(listOf(r.data)), source: 'rooms' };
  } catch {
    return { rooms: [], source: 'none' };
  }
}

/** Label of a room in a picker: "101 · Floor 1 · Deluxe". */
export function roomChoiceLabel(r: RoomChoice): string {
  const type = typeof r.room_type === 'string' ? r.room_type : (r.room_type?.name ?? '');
  return [r.room_number, r.floor == null || r.floor === '' ? '' : /^-?\d+$/.test(String(r.floor)) ? t('Floor {number}', { number: r.floor }) : String(r.floor), type].filter(Boolean).join(' · ');
}
