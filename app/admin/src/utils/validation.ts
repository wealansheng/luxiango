import type { Field } from '../types/system';

export function validateFields(fields: Field[], form: Record<string, any>, editing: boolean) { for (const field of fields) if (field.required && !(editing && field.createOnly) && !String(form[field.key] || '').trim()) return `请填写${field.label}`; if (form.password && (form.password.length < 8 || new TextEncoder().encode(form.password).length > 72)) return '密码至少 8 个字符，UTF-8 长度不超过 72 字节'; return ''; }
