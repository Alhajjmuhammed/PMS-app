import { useQuery } from '@tanstack/react-query';
import { reportsApi } from '../services/apiServices';

// Dashboard stats
export const useDashboardStats = () => {
  return useQuery({
    queryKey: ['reports', 'dashboard'],
    queryFn: () => reportsApi.dashboard(),
    refetchInterval: 60000, // Refetch every minute
  });
};

// Occupancy report
export const useOccupancyReport = (params: any) => {
  // Backend reads `start` / `end`; accept start_date / end_date too
  const start = params?.start ?? params?.start_date;
  const end = params?.end ?? params?.end_date;
  return useQuery({
    queryKey: ['reports', 'occupancy', start, end],
    queryFn: () => reportsApi.occupancy({ start, end }),
    enabled: !!start && !!end,
  });
};

// Revenue report
export const useRevenueReport = (params: any) => {
  // Backend reads `start` / `end`; accept start_date / end_date too
  const start = params?.start ?? params?.start_date;
  const end = params?.end ?? params?.end_date;
  return useQuery({
    queryKey: ['reports', 'revenue', start, end],
    queryFn: () => reportsApi.revenue({ start, end }),
    enabled: !!start && !!end,
  });
};

// Daily statistics
export const useDailyStats = (date: string) => {
  return useQuery({
    queryKey: ['reports', 'daily', date],
    queryFn: () => reportsApi.dailyStats(date),
    enabled: !!date,
  });
};
