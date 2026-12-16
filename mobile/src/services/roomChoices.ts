/**
 * Rooms for pickers (maintenance report, ...). GET /rooms/choices/ answers
 * [{id, room_number, floor, room_type}] without rooms.view. An older server has
 * no such endpoint (404): then /rooms/ is read, but only with rooms.view.
 * Otherwise there is no list and the screen falls back to free text.
 */
import api from './api';

export interface RoomChoice {
  id: number;
  room_number: string;
  floor?: number | string | null;
  room_type?: any;
}

export interface RoomChoicesResult {
  rooms: RoomChoice[];
  source: 'choices' | 'rooms' | 'none';
}

const statusOf = (err: any): number | undefined => err?.statusCode ?? err?.response?.status;

const normalise = (data: any): RoomChoice[] => {
  const list = Array.isArray(data) ? data : (Array.isArray(data?.results) ? data.results : []);
  return list
    .filter((r: any) => r && r.id != null)
    .map((r: any) => ({ id: r.id, room_number: String(r.room_number ?? r.id), floor: r.floor, room_type: r.room_type }));
};

export async function loadRoomChoices(canReadRooms: boolean): Promise<RoomChoicesResult> {
  try {
    const r = await api.get('/rooms/choices/');
    return { rooms: normalise(r.data), source: 'choices' };
  } catch (err) {
    const status = statusOf(err);
    if (!status || status >= 500) throw err;   // not reached: ask again, it does not mean "no list for you"
    if (status !== 404 && status !== 405) return { rooms: [], source: 'none' };
  }
  if (!canReadRooms) return { rooms: [], source: 'none' };
  try {
    const r = await api.get('/rooms/');
    return { rooms: normalise(r.data), source: 'rooms' };
  } catch (err) {
    const status = statusOf(err);
    if (!status || status >= 500) throw err;
    return { rooms: [], source: 'none' };
  }
}

/** The room with this number (exact, case-insensitive), or null. */
export function findRoomByNumber(rooms: RoomChoice[], number: string): RoomChoice | null {
  const n = number.trim().toLowerCase();
  if (!n) return null;
  return rooms.find((r) => r.room_number.trim().toLowerCase() === n) ?? null;
}
