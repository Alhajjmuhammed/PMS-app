'use client';

import { useState, useEffect } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import Link from 'next/link';
import Layout from '@/components/Layout';
import { EnvelopeIcon, PlusIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, thClass, stackCell, stackHead, stackRow, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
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

/** The emails that are really sent with the hotel's own words (guest_email.py on the server). */
const TRIGGER_EVENTS = [
  { value: 'RESERVATION_CONFIRMED', label: msg('Booking confirmed') },
  { value: 'RESERVATION_CANCELLED', label: msg('Booking cancelled') },
  { value: 'PRE_ARRIVAL', label: msg('Reminder the day before arrival') },
];
const isUsed = (event: string) => TRIGGER_EVENTS.some((e) => e.value === event);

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
      trigger_event: template.trigger_event || '',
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
          subtitle={t('Your own words for the emails to guests')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={
            <button onClick={handleCreate} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" />{' '}{t('New Template')}
            </button>
          }
        />

        <div role="note" className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          {tNodes('Without a template the guest gets our standard text. With an active one, your subject and text are used, and the table with dates, rooms and price is added below. Choose which emails are sent in {page}.', {
            page: <Link href="/settings/guest-emails" className="font-semibold text-brand-600 hover:text-brand-700">{t('Emails to guests')}</Link>,
          })}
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
            <table className="table-actions w-full text-sm">
              <thead className={stackHead}>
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
                  <tr key={template.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} font-semibold text-slate-800`}>{template.name}</td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-100 text-blue-800">
                        {eventLabel(template)}
                      </span>
                      {!isUsed(template.trigger_event) && <span className="mt-1 block text-xs text-amber-700">{t('Not used: no such email is sent')}</span>}
                    </td>
                    <td className={`${tdClass} text-xs text-slate-600 hidden md:table-cell`}>{template.subject}</td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                          template.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {template.is_active ? t('Active') : t('Inactive')}
                      </span>
                    </td>
                    <td className={`${tdClass} ${stackCell} text-right`}>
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
              {!isUsed(formData.trigger_event) && (
                <option value={formData.trigger_event}>{t('{event} (not used)', { event: editingTemplate ? eventLabel(editingTemplate) : '' })}</option>
              )}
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
