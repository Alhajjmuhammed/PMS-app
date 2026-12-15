'use client';

import { useState, useEffect } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import Layout from '@/components/Layout';
import { EnvelopeIcon, PlusIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { t, msg } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

/** Server templates: /api/v1/notifications/templates/ (permission notifications.templates). */
const BASE = '/api/v1/notifications/templates/';

interface EmailTemplate {
  id: number;
  name: string;
  subject: string;
  body: string;
  trigger_event: string;
  trigger_event_display?: string;
  template_type: string;
  is_active: boolean;
}

const TRIGGER_EVENTS = [
  { value: 'RESERVATION_CREATED', label: msg('Reservation created') },
  { value: 'RESERVATION_CONFIRMED', label: msg('Reservation confirmed') },
  { value: 'RESERVATION_CANCELLED', label: msg('Reservation cancelled') },
  { value: 'CHECK_IN', label: msg('Check-in') },
  { value: 'CHECK_OUT', label: msg('Check-out') },
  { value: 'PRE_ARRIVAL', label: msg('Pre-arrival') },
  { value: 'POST_STAY', label: msg('Post-stay feedback') },
  { value: 'PAYMENT_RECEIVED', label: msg('Payment received') },
  { value: 'INVOICE_GENERATED', label: msg('Invoice generated') },
  { value: 'HOUSEKEEPING_COMPLETE', label: msg('Housekeeping complete') },
  { value: 'MAINTENANCE_ASSIGNED', label: msg('Maintenance assigned') },
  { value: 'MAINTENANCE_COMPLETE', label: msg('Maintenance complete') },
  { value: 'CUSTOM', label: msg('Custom (sent by hand)') },
];

const EMPTY_FORM = { name: '', subject: '', body: '', trigger_event: 'RESERVATION_CONFIRMED', is_active: true };

export default function EmailTemplatesPage() {
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState<EmailTemplate | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<EmailTemplate | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [formData, setFormData] = useState(EMPTY_FORM);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = async () => {
    try {
      const r = await api.get<any>(BASE, { params: { template_type: 'EMAIL' } });
      setTemplates(Array.isArray(r.data) ? r.data : (r.data?.results ?? []));
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load the templates')), false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const handleCreate = () => {
    setEditingTemplate(null);
    setFormData(EMPTY_FORM);
    setShowModal(true);
  };

  const handleEdit = (template: EmailTemplate) => {
    setEditingTemplate(template);
    setFormData({
      name: template.name,
      subject: template.subject ?? '',
      body: template.body ?? '',
      trigger_event: template.trigger_event || 'CUSTOM',
      is_active: template.is_active,
    });
    setShowModal(true);
  };

  const handleSave = async () => {
    if (!formData.name.trim() || !formData.subject.trim() || !formData.body.trim()) {
      showToast(t('Name, subject and body are required'), false);
      return;
    }
    setSaving(true);
    const payload = { ...formData, template_type: 'EMAIL' };
    try {
      if (editingTemplate) await api.patch(`${BASE}${editingTemplate.id}/`, payload);
      else await api.post(BASE, payload);
      showToast(editingTemplate ? t('Template updated') : t('Template created'));
      setShowModal(false);
      await load();
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to save the template')), false);
    } finally {
      setSaving(false);
    }
  };

  // Confirmation is shown by the ConfirmDialog below (replaces window.confirm).
  const handleDelete = async (id: number) => {
    setDeleteConfirm(null);
    try {
      await api.delete(`${BASE}${id}/`);
      showToast(t('Template deleted'));
      await load();
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to delete the template')), false);
    }
  };

  const eventLabel = (tpl: EmailTemplate) =>
    t(TRIGGER_EVENTS.find((e) => e.value === tpl.trigger_event)?.label || tpl.trigger_event_display || tpl.trigger_event || '—');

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
        <Toast toast={toast} />
        <PageHeader
          icon={EnvelopeIcon}
          title={t('Email Templates')}
          subtitle={t('Emails the property sends to guests (saved on the server)')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={
            <button onClick={handleCreate} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" />{' '}{t('New Template')}
            </button>
          }
        />

        {/* No code sends from these templates yet; the page is left out of the settings menu until it does. */}
        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          {t('These templates are not used yet: the system does not send any email from them.')}
        </div>

        <StatGrid cols={3}>
          <StatCard label={t('Templates')} value={templates.length} />
          <StatCard label={t('Active')} value={templates.filter((tpl) => tpl.is_active).length} tone="green" />
          <StatCard label={t('Inactive')} value={templates.filter((tpl) => !tpl.is_active).length} />
        </StatGrid>

        {/* Templates Table */}
        {loading ? (
          <LoadingState />
        ) : templates.length === 0 ? (
          <EmptyState icon={EnvelopeIcon} title={t('No email templates')} />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Template Name')}</th>
                  <th className={thClass}>{t('Sent on')}</th>
                  <th className={`${thClass} hidden md:table-cell`}>{t('Subject')}</th>
                  <th className={thClass}>{t('Status')}</th>
                  <th className={`${thClass} !text-right`}>{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {templates.map((template) => (
                  <tr key={template.id} className={trClass}>
                    <td className={`${tdClass} font-semibold text-slate-800`}>{template.name}</td>
                    <td className={tdClass}>
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-100 text-blue-800">
                        {eventLabel(template)}
                      </span>
                    </td>
                    <td className={`${tdClass} text-xs text-slate-600 hidden md:table-cell`}>{template.subject}</td>
                    <td className={tdClass}>
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                          template.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {template.is_active ? t('Active') : t('Inactive')}
                      </span>
                    </td>
                    <td className={`${tdClass} text-right`}>
                      <div className="flex items-center justify-end gap-0.5">
                        <button onClick={() => handleEdit(template)} title={t('Edit')}
                          className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                          <PencilSquareIcon className="w-4 h-4" />
                        </button>
                        <button onClick={() => setDeleteConfirm(template)} title={t('Delete')}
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
        title={editingTemplate ? t('Edit Template') : t('Create Template')}
        subtitle={editingTemplate ? t('Update the email template') : t('Fill in the details below')}
        wide
        footer={<SlideOverActions onCancel={() => setShowModal(false)} onSave={handleSave} saving={saving} saveLabel={editingTemplate ? t('Update Template') : t('Create Template')} />}
      >
        <FormSection title={t('Template Details')}>
          <div>
            <label className={labelClass}>{t('Template Name *')}</label>
            <input
              className={inputClass}
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder={t('e.g., Booking Confirmation')}
              required
            />
          </div>

          <div>
            <label className={labelClass}>{t('Sent on')}</label>
            <select
              className={inputClass}
              value={formData.trigger_event}
              onChange={(e) => setFormData({ ...formData, trigger_event: e.target.value })}
            >
              {TRIGGER_EVENTS.map((ev) => (
                <option key={ev.value} value={ev.value}>
                  {t(ev.label)}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center">
            <input
              type="checkbox"
              id="active"
              checked={formData.is_active}
              onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
              className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
            />
            <label htmlFor="active" className="ml-2 block text-sm text-gray-700">
              {t('Template is active')}
            </label>
          </div>
        </FormSection>

        <FormSection title={t('Content')}>
          <div>
            <label className={labelClass}>{t('Subject Line *')}</label>
            <input
              className={inputClass}
              value={formData.subject}
              onChange={(e) => setFormData({ ...formData, subject: e.target.value })}
              placeholder={t('Your reservation is confirmed')}
              required
            />
          </div>

          <div>
            <label className={labelClass}>{t('Email Body *')}</label>
            <textarea
              className={`${inputClass} resize-y`}
              rows={10}
              value={formData.body}
              onChange={(e) => setFormData({ ...formData, body: e.target.value })}
              placeholder={'Dear {{guest_name}},\n\nYour reservation has been confirmed...'}
              required
            />
            <p className="text-xs text-gray-500 mt-1">{t('Use variables from the list below')}</p>
          </div>
        </FormSection>

        {/* Available Variables */}
        <FormSection title={t('Available Variables')}>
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
        title={t('Delete Template')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <span className="font-semibold text-slate-700">{deleteConfirm?.name}</span> })}
        onConfirm={() => deleteConfirm && handleDelete(deleteConfirm.id)}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
