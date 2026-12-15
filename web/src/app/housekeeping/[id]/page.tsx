'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { canWorkOnHkTask } from '@/lib/objectRules';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, hotelTime } from '@/lib/dates';
import { format } from 'date-fns';
import { ArrowLeftIcon, ClipboardDocumentListIcon, PlayIcon, CheckCircleIcon } from '@heroicons/react/24/outline';
import { PageHeader, LoadingState, DetailSection, btnPrimary, btnSecondary } from '@/components/ui';

export default function TaskDetailPage() {
  const params = useParams();
  const router = useRouter();
  const { permissions, user } = useAuth();
  const [task, setTask] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (params.id) {
      loadTask();
    }
  }, [params.id]);

  const loadTask = async () => {
    try {
      const response = await api.get(`/api/v1/housekeeping/tasks/${params.id}/`);
      setTask(response.data);
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to load task. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  // Status changes go through the workflow actions (start / complete); the
  // task's status field itself is read-only on the API.
  const runAction = async (action: 'start' | 'complete') => {
    try {
      setError(null);
      await api.post(`/api/v1/housekeeping/tasks/${params.id}/${action}/`);
      await loadTask();
    } catch (err: any) {
      setError(apiErrorMessage(err, 'Failed to update the task. Please try again.'));
    }
  };

  const getPriorityBadge = (priority: string) => {
    // API priorities are upper-case: LOW / NORMAL / HIGH / URGENT
    const colors: Record<string, string> = {
      URGENT: 'bg-red-200 text-red-900',
      HIGH: 'bg-red-100 text-red-800',
      NORMAL: 'bg-yellow-100 text-yellow-800',
      MEDIUM: 'bg-yellow-100 text-yellow-800',
      LOW: 'bg-green-100 text-green-800',
    };
    const key = (priority || 'NORMAL').toUpperCase();
    return (
      <span className={`px-2.5 py-0.5 text-xs font-semibold rounded-full ${colors[key] ?? 'bg-slate-100 text-slate-700'}`}>
        {key}
      </span>
    );
  };

  // Offered only when the server would accept it (api/object_perms.py check_hk_task).
  const canStart = task?.status === 'PENDING' && canWorkOnHkTask(permissions, user?.id, task, 'start');
  const canComplete = (task?.status === 'PENDING' || task?.status === 'IN_PROGRESS')
    && canWorkOnHkTask(permissions, user?.id, task, 'complete');

  const crumbs = [{ label: 'Housekeeping', href: '/housekeeping' }];
  const backButton = (
    <button onClick={() => router.back()} className={btnSecondary}>
      <ArrowLeftIcon className="w-4 h-4" /> Back
    </button>
  );

  if (loading) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={ClipboardDocumentListIcon} title="Task" crumbs={crumbs} actions={backButton} />
          <LoadingState />
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={ClipboardDocumentListIcon}
          title={`Task #${task?.id ?? ''}`}
          subtitle={task?.room_number ? `Room ${task.room_number}` : undefined}
          crumbs={crumbs}
          actions={backButton}
        />

        {error && (
          <div className="px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{error}</div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
            <DetailSection title="Task Details" rows={[
              ['Room Number', task?.room_number || 'N/A'],
              ['Task Type', <span key="type" className="capitalize">{task?.task_type?.replace('_', ' ') || 'N/A'}</span>],
              ['Priority', getPriorityBadge(task?.priority || 'NORMAL')],
              ['Status', <span key="status" className="capitalize">{task?.status?.replace('_', ' ').toLowerCase() || 'N/A'}</span>],
            ]} />
          </div>

          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
            <DetailSection title="Assignment" rows={[
              // API returns assigned_to (id) + assigned_to_name, not a nested user
              ['Assigned To', task?.assigned_to_name || (task?.assigned_to ? `User #${task.assigned_to}` : 'Unassigned')],
              ['Scheduled', task?.scheduled_date ? format(parseLocalDate(task.scheduled_date), 'PP') : 'N/A'],
              ...(task?.started_at
                ? [['Started', format(hotelTime(task.started_at), 'PPpp')] as [string, string]]
                : []),
              ...(task?.completed_at
                ? [['Completed', format(hotelTime(task.completed_at), 'PPpp')] as [string, string]]
                : []),
            ]} />
          </div>
        </div>

        {task?.notes && (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Notes</p>
            <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3">{task.notes}</p>
          </div>
        )}

        {(canStart || canComplete) && <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Actions</p>
          <div className="flex gap-3 flex-wrap">
            {canStart && (
              <button onClick={() => runAction('start')} className={btnPrimary}>
                <PlayIcon className="w-4 h-4" /> Start Task
              </button>
            )}
            {canComplete && (
              <button onClick={() => runAction('complete')}
                className="inline-flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-4 py-2.5 rounded-xl transition-colors shadow-sm">
                <CheckCircleIcon className="w-4 h-4" /> Mark Complete
              </button>
            )}
          </div>
        </div>}
      </div>
    </Layout>
  );
}
