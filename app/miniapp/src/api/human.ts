import type { HumanCard, HumanField, HumanRequest, HumanValues } from '../types/chat';

const record = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const string = (value: unknown, max: number): value is string => typeof value === 'string' && value.length <= max;
const assert = (condition: unknown): void => { if (!condition) throw new Error('确认卡片格式异常，请重新发送需求。'); };

export function parseHumanCard(value: unknown): HumanCard {
  assert(record(value));
  const card = value as Record<string, unknown>;
  assert(string(card.title, 80) && string(card.submit_label, 40) && string(card.cancel_label, 40));
  assert(Array.isArray(card.fields) && card.fields.length > 0 && card.fields.length <= 8);
  const keys = new Set<string>();
  for (const field of card.fields as unknown[]) {
    assert(record(field));
    const item = field as Record<string, unknown>;
    assert(string(item.key, 40) && /^[a-z][a-z0-9_]*$/.test(item.key) && !['__proto__', 'constructor', 'prototype'].includes(item.key)
      && !keys.has(item.key) && string(item.label, 160) && typeof item.required === 'boolean');
    keys.add(item.key as string);
    if (item.type === 'text') {
      assert(Number.isInteger(item.max_length) && Number(item.max_length) > 0 && Number(item.max_length) <= 160
        && string(item.default, Number(item.max_length)) && (item.placeholder === undefined || string(item.placeholder, 160)));
    } else {
      assert(['single_select', 'multi_select'].includes(item.type as string) && Array.isArray(item.options)
        && item.options.length > 0 && item.options.length <= 8);
      const options = new Set<string>();
      for (const raw of item.options as unknown[]) {
        assert(record(raw));
        const option = raw as Record<string, unknown>;
        assert(string(option.value, 40) && !!option.value && !options.has(option.value) && string(option.label, 160)
          && (option.description === undefined || string(option.description, 160)));
        options.add(option.value as string);
      }
      if (item.type === 'single_select') assert(string(item.default, 40) && (item.default === '' || options.has(item.default)));
      else assert(Array.isArray(item.default) && item.default.length <= 4
        && new Set(item.default).size === item.default.length && item.default.every(key => typeof key === 'string' && options.has(key)));
    }
    if (item.visible_when !== undefined) assert(record(item.visible_when)
      && string(item.visible_when.field, 40) && string(item.visible_when.value, 40));
  }
  const fields = card.fields as HumanField[];
  for (const field of fields) if (field.visible_when) {
    const parent = fields.find(item => item.key === field.visible_when!.field);
    assert(parent?.type === 'single_select' && parent.options.some(option => option.value === field.visible_when!.value));
  }
  return card as unknown as HumanCard;
}

export function cardFor(request: HumanRequest): HumanCard {
  if (request.card) return request.card;
  // 仅兼容旧版没有 card 的事件；新版标签和控件全部来自 Agent 的结构化卡片。
  const labels: Record<string, string> = { city: '城市', origin: '起点', destination: '终点', travel_date: '出行日期' };
  return { title: '完善出行信息', submit_label: '继续规划', cancel_label: '取消', fields: request.fields.map(key => ({
    key, label: labels[key] || key, type: 'text', required: true, default: '', max_length: 100,
    placeholder: `请输入${labels[key] || key}`,
  })) };
}

export function visibleFields(card: HumanCard, values: HumanValues): HumanField[] {
  return card.fields.filter(field => !field.visible_when || values[field.visible_when.field] === field.visible_when.value);
}

export function initialValues(card: HumanCard): HumanValues {
  return Object.fromEntries(card.fields.map(field => [field.key, Array.isArray(field.default) ? [...field.default] : field.default]));
}

export function submittedValues(card: HumanCard, values: HumanValues): HumanValues {
  return Object.fromEntries(visibleFields(card, values).map(field => {
    const value = values[field.key] ?? field.default;
    return [field.key, Array.isArray(value) ? [...value] : value.trim()];
  }));
}

export function submittedCustomValues(card: HumanCard, values: HumanValues, custom: Record<string, string>): Record<string, string> {
  return Object.fromEntries(visibleFields(card, values).filter(field => field.type !== 'text' && custom[field.key]?.trim())
    .map(field => [field.key, custom[field.key].trim()]));
}

export function validateValues(card: HumanCard, values: HumanValues, custom: Record<string, string> = {}): Record<string, string> {
  const errors: Record<string, string> = {};
  const visible = visibleFields(card, values);
  for (const [key, value] of Object.entries(custom)) {
    if (!visible.some(field => field.key === key && field.type !== 'text') || typeof value !== 'string' || value.length > 160) {
      errors[key] = '其他输入无效，最多160个字符';
    }
  }
  for (const field of visible) {
    const value = values[field.key] ?? field.default;
    const other = typeof custom[field.key] === 'string' ? custom[field.key].trim() : '';
    if (field.required && !other && (!value || Array.isArray(value) && !value.length || typeof value === 'string' && !value.trim())) {
      errors[field.key] = `请填写或选择${field.label}`;
    } else if (field.type === 'text' && (typeof value !== 'string' || value.length > field.max_length)) {
      errors[field.key] = `${field.label}最多${field.max_length}个字符`;
    } else if (field.type === 'single_select' && (typeof value !== 'string' || other && value || value && !field.options.some(option => option.value === value))) {
      errors[field.key] = `请选择有效的${field.label}`;
    } else if (field.type === 'multi_select' && Array.isArray(value) && value.length + Number(!!other) > 4) {
      errors[field.key] = `${field.label}最多选择4项`;
    } else if (field.type === 'multi_select' && (!Array.isArray(value) || new Set(value).size !== value.length
      || value.some(key => !field.options.some(option => option.value === key)))) {
      errors[field.key] = `请选择有效的${field.label}`;
    }
  }
  return errors;
}

export function humanSummary(card: HumanCard, values: HumanValues, custom: Record<string, string> = {}): string {
  return visibleFields(card, values).map(field => {
    const value = values[field.key];
    const other = custom[field.key]?.trim();
    if ((value === undefined || value === '') && !other) return '';
    const label = (key: string) => {
      const option = field.type === 'text' ? undefined : field.options.find(item => item.value === key);
      return option ? option.label + (option.description ? `（${option.description}）` : '') : key;
    };
    const selected = Array.isArray(value) ? value.map(label).join('、') : value ? label(value) : '';
    const text = [selected, other ? `其他：${other}` : ''].filter(Boolean).join('、') || '未选择';
    return `${field.label}：${text}`;
  }).filter(Boolean).join('；') || '已提交信息';
}
