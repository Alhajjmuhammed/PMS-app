'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import clsx from 'clsx';
import { ClipboardDocumentListIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, btnPrimary, btnSecondary, labelClass, inputClass } from '@/components/ui';

export default function CreateTaskPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formData, setFormData] = useState({
    room_id: '',
    task_type: 'cleaning',
    priority: 'medium',
    assigned_to_id: '',
    notes: '',
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    try {
      setLoading(true);
      await api.post('/api/v1/housekeeping/tasks/', formData);
      router.push('/housekeeping');
    } catch (error) {
      setError('Failed to create task. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={ClipboardDocumentListIcon}
          title="Create Housekeeping Task"
          subtitle="Fill in the details below"
          crumbs={[{ label: 'Housekeeping', href: '/housekeeping' }]}
          actions={
            <button onClick={() => router.back()} className={btnSecondary}>
              Cancel
            </button>
          }
        />

        {error && (
          <div className="max-w-2xl px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{error}</div>
        )}

        <form onSubmit={handleSubmit} className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
          <div className="p-6 space-y-5">
            <FormSection title="Task Details">
              <div>
                <label className={labelClass}>Room ID *</label>
                <input
                  type="number"
                  value={formData.room_id}
                  onChange={(e) => setFormData({ ...formData, room_id: e.target.value })}
                  required
                  className={inputClass}
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>Task Type</label>
                  <select
                    value={formData.task_type}
                    onChange={(e) => setFormData({ ...formData, task_type: e.target.value })}
                    className={inputClass}
                  >
                    <option value="cleaning">Cleaning</option>
                    <option value="turndown">Turndown Service</option>
                    <option value="inspection">Inspection</option>
                    <option value="deep_clean">Deep Clean</option>
                    <option value="linen_change">Linen Change</option>
                  </select>
                </div>

                <div>
                  <label className={labelClass}>Priority</label>
                  <select
                    value={formData.priority}
                    onChange={(e) => setFormData({ ...formData, priority: e.target.value })}
                    className={inputClass}
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </div>
              </div>
            </FormSection>

            <FormSection title="Assignment">
              <div>
                <label className={labelClass}>Assign to User ID <span className="text-gray-400 font-normal">(optional)</span></label>
                <input
                  type="number"
                  value={formData.assigned_to_id}
                  onChange={(e) => setFormData({ ...formData, assigned_to_id: e.target.value })}
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>Notes</label>
                <textarea
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                  rows={4}
                  className={clsx(inputClass, 'resize-none')}
                />
              </div>
            </FormSection>
          </div>

          <div className="px-6 py-4 border-t border-gray-200 bg-gray-50 flex items-center justify-end gap-3">
            <button type="button" onClick={() => router.back()} className={btnSecondary}>
              Cancel
            </button>
            <button type="submit" disabled={loading} className={btnPrimary}>
              {loading ? 'Creating…' : 'Create Task'}
            </button>
          </div>
        </form>
      </div>
    </Layout>
  );
}
