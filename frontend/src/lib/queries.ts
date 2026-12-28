import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { stayProblem } from "./dates";
import type { Booking, MenuCategory, PublicPhoto, Quote, Room } from "./types";

export interface RoomSearch {
  check_in?: string;
  check_out?: string;
  guests?: number;
  max_price?: number;
  available_only?: boolean;
  sort?: string;
}

export function useRooms(search: RoomSearch = {}) {
  const datesOk = !!search.check_in && !!search.check_out && !stayProblem(search.check_in, search.check_out);
  const query = {
    guests: search.guests,
    max_price: search.max_price,
    sort: search.sort,
    check_in: datesOk ? search.check_in : undefined,
    check_out: datesOk ? search.check_out : undefined,
    available_only: datesOk && search.available_only ? true : undefined,
  };
  return useQuery({
    queryKey: ["rooms", query],
    queryFn: ({ signal }) => api<Room[]>("/api/rooms", { query, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRoom(slug: string | undefined) {
  return useQuery({
    queryKey: ["room", slug],
    queryFn: ({ signal }) => api<Room>(`/api/rooms/${encodeURIComponent(slug ?? "")}`, { signal }),
    enabled: !!slug,
  });
}

export function useQuote(roomId: number | undefined, checkIn: string, checkOut: string, guests: number) {
  const ready = !!roomId && !stayProblem(checkIn, checkOut);
  return useQuery({
    queryKey: ["quote", roomId, checkIn, checkOut, guests],
    queryFn: ({ signal }) =>
      api<Quote>(`/api/rooms/${roomId}/quote`, { query: { check_in: checkIn, check_out: checkOut, guests }, signal }),
    enabled: ready,
    staleTime: 15_000,
    placeholderData: keepPreviousData,
  });
}

export function usePhotos(category: "all" | "hotel" | "restaurant" | "rooms" = "all") {
  return useQuery({
    queryKey: ["photos", category],
    queryFn: ({ signal }) => api<PublicPhoto[]>("/api/gallery", { query: { category }, signal }),
    staleTime: 5 * 60_000,
  });
}

export function useBookingLookup(reference: string | undefined, email: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["booking", reference, email],
    queryFn: ({ signal }) => api<Booking>("/api/bookings/lookup", { query: { reference, email }, signal }),
    enabled: enabled && !!reference && !!email,
    retry: false,
  });
}

export function useMenu() {
  return useQuery({
    queryKey: ["menu"],
    queryFn: ({ signal }) => api<MenuCategory[]>("/api/menu", { signal }),
    staleTime: 60_000,
  });
}
