'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { EnvelopeIcon, PlusIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog,
  btnPrimary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

const STORAGE_KEY = 'pms_email_templates';

const DEFAULT_TEMPLATES: EmailTemplate[] = [
  { id: 1, name: 'Reservation Confirmation', subject: 'Your reservation is confirmed', body: 'Dear {{guest_name}},\n\nYour reservation has been confirmed...', category: 'confirmation', active: true, created_at: new Date().toISOString() },
  { id: 2, name: 'Check-in Reminder', subject: 'Your check-in is tomorrow', body: 'Dear {{guest_name}},\n\nThis is a reminder that your check-in is scheduled for tomorrow...', category: 'reminder', active: true, created_at: new Date().toISOString() },
];

interface EmailTemplate {
  id: number;
  name: string;
  subject: string;
  body: string;
  category: string;
  active: boolean;
  created_at: string;
}

function loadFromStorage(): EmailTemplate[] {
  if (typeof window === 'undefined') return DEFAULT_TEMPLATES;
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved ? JSON.parse(saved) : DEFAULT_TEMPLATES;
  } catch { return DEFAULT_TEMPLATES; }
}

function saveToStorage(templates: EmailTemplate[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(templates));
}

export default function EmailTemplatesPage() {
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState<EmailTemplate | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<EmailTemplate | null>(null);
  const [formData, setFormData] = useState({
    name: '',
    subject: '',
    body: '',
    category: 'reservation',
    active: true,
  });

  useEffect(() => {
    setTemplates(loadFromStorage());
    setLoading(false);
  }, []);

  const handleCreate = () => {
    setEditingTemplate(null);
    setFormData({
      name: '',
      subject: '',
      body: '',
      category: 'reservation',
      active: true,
    });
    setShowModal(true);
  };

  const handleEdit = (template: EmailTemplate) => {
    setEditingTemplate(template);
    setFormData({
      name: template.name,
      subject: template.subject,
      body: template.body,
      category: template.category,
      active: template.active,
    });
    setShowModal(true);
  };

  const handleSave = async () => {
    let updated: EmailTemplate[];
    if (editingTemplate) {
      updated = templates.map((t) =>
        t.id === editingTemplate.id ? { ...t, ...formData } : t
      );
    } else {
      const newTpl: EmailTemplate = {
        ...formData,
        id: Date.now(),
        created_at: new Date().toISOString(),
      };
      updated = [...templates, newTpl];
    }
    saveToStorage(updated);
    setTemplates(updated);
    setShowModal(false);
  };

  // Confirmation is shown by the ConfirmDialog below (replaces window.confirm).
  const handleDelete = async (id: number) => {
    setDeleteConfirm(null);
    const updated = templates.filter((t) => t.id !== id);
    saveToStorage(updated);
    setTemplates(updated);
  };

  const categories = [
    { value: 'reservation', label: 'Reservation' },
    { value: 'check_in', label: 'Check-in' },
    { value: 'check_out', label: 'Check-out' },
    { value: 'payment', label: 'Payment' },
    { value: 'confirmation', label: 'Confirmation' },
    { value: 'reminder', label: 'Reminder' },
    { value: 'marketing', label: 'Marketing' },
    { value: 'feedback', label: 'Feedback' },
  ];

  const variables = [
    '{{guest_name}}',
    '{{guest_email}}',
    '{{reservation_id}}',
    '{{check_in_date}}',
    '{{check_out_date}}',
    '{{room_number}}',
    '{{room_type}}',
    '{{total_amount}}',
    '{{property_name}}',
    '{{property_phone}}',
  ];

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={EnvelopeIcon}
          title="Email Templates"
          subtitle="Manage automated email templates"
          crumbs={[{ label: 'Settings', href: '/settings' }]}
          actions={
            <button onClick={handleCreate} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> New Template
            </button>
          }
        />

        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>Saved on this device only.</strong> These templates are stored in this browser only. They are not sent to the server and are not used for emails the system sends.
        </div>

        <StatGrid cols={3}>
          <StatCard label="Templates" value={templates.length} />
          <StatCard label="Active" value={templates.filter((t) => t.active).length} tone="green" />
          <StatCard label="Inactive" value={templates.filter((t) => !t.active).length} />
        </StatGrid>

        {/* Templates Table */}
        {loading ? (
          <LoadingState />
        ) : templates.length === 0 ? (
          <EmptyState icon={EnvelopeIcon} title="No email templates" />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>Template Name</th>
                  <th className={thClass}>Category</th>
                  <th className={`${thClass} hidden md:table-cell`}>Subject</th>
                  <th className={thClass}>Status</th>
                  <th className={`${thClass} !text-right`}>Actions</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {templates.map((template) => (
                  <tr key={template.id} className={trClass}>
                    <td className={`${tdClass} font-semibold text-slate-800`}>{template.name}</td>
                    <td className={tdClass}>
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-100 text-blue-800 capitalize">
                        {template.category.replace('_', ' ')}
                      </span>
                    </td>
                    <td className={`${tdClass} text-xs text-slate-600 hidden md:table-cell`}>{template.subject}</td>
                    <td className={tdClass}>
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                          template.active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {template.active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className={`${tdClass} text-right`}>
                      <div className="flex items-center justify-end gap-0.5">
                        <button onClick={() => handleEdit(template)} title="Edit"
                          className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                          <PencilSquareIcon className="w-4 h-4" />
                        </button>
                        <button onClick={() => setDeleteConfirm(template)} title="Delete"
                          className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors">
                          <TrashIcon className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}
      </div>

      {/* Template Editor panel */}
      <SlideOver
        open={showModal}
        onClose={() => setShowModal(false)}
        icon={EnvelopeIcon}
        title={editingTemplate ? 'Edit Template' : 'Create Template'}
        subtitle={editingTemplate ? 'Update the email template' : 'Fill in the details below'}
        wide
        footer={<SlideOverActions onCancel={() => setShowModal(false)} onSave={handleSave} saveLabel={editingTemplate ? 'Update Template' : 'Create Template'} />}
      >
        <FormSection title="Template Details">
          <div>
            <label className={labelClass}>Template Name *</label>
            <input
              className={inputClass}
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder="e.g., Booking Confirmation"
              required
            />
          </div>

          <div>
            <label className={labelClass}>Category</label>
            <select
              className={inputClass}
              value={formData.category}
              onChange={(e) => setFormData({ ...formData, category: e.target.value })}
            >
              {categories.map((cat) => (
                <option key={cat.value} value={cat.value}>
                  {cat.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center">
            <input
              type="checkbox"
              id="active"
              checked={formData.active}
              onChange={(e) => setFormData({ ...formData, active: e.target.checked })}
              className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
            />
            <label htmlFor="active" className="ml-2 block text-sm text-gray-700">
              Template is active
            </label>
          </div>
        </FormSection>

        <FormSection title="Content">
          <div>
            <label className={labelClass}>Subject Line *</label>
            <input
              className={inputClass}
              value={formData.subject}
              onChange={(e) => setFormData({ ...formData, subject: e.target.value })}
              placeholder="Your reservation is confirmed"
              required
            />
          </div>

          <div>
            <label className={labelClass}>Email Body *</label>
            <textarea
              className={`${inputClass} resize-y`}
              rows={10}
              value={formData.body}
              onChange={(e) => setFormData({ ...formData, body: e.target.value })}
              placeholder="Dear {{guest_name}},&#10;&#10;Your reservation has been confirmed..."
              required
            />
            <p className="text-xs text-gray-500 mt-1">Use variables from the list below</p>
          </div>
        </FormSection>

        {/* Available Variables */}
        <FormSection title="Available Variables">
          <div className="bg-slate-50 p-4 rounded-xl flex flex-wrap gap-2">
            {variables.map((variable, index) => (
              <button
                key={index}
                type="button"
                onClick={() => {
                  const newBody = formData.body + ' ' + variable;
                  setFormData({ ...formData, body: newBody });
                }}
                className="text-xs font-mono px-2 py-1 bg-white border border-slate-200 rounded-lg hover:bg-brand-50 hover:border-brand-300 transition-colors"
              >
                {variable}
              </button>
            ))}
          </div>
        </FormSection>
      </SlideOver>

      <ConfirmDialog
        open={!!deleteConfirm}
        title="Delete Template"
        message={<>Are you sure you want to delete <span className="font-semibold text-slate-700">{deleteConfirm?.name}</span>?</>}
        onConfirm={() => deleteConfirm && handleDelete(deleteConfirm.id)}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
