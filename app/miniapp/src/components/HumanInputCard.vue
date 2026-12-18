<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { HumanRequest, HumanValues } from '../types/chat';
import { cardFor, initialValues, submittedValues, submittedCustomValues, validateValues, visibleFields } from '../api/human';

const props = defineProps<{ request: HumanRequest; busy: boolean; error?: string }>();
const emit = defineEmits<{ (event: 'submit', submission: { values: HumanValues; custom_values: Record<string, string> }): void; (event: 'cancel'): void }>();
const card = computed(() => cardFor(props.request));
const values = ref<HumanValues>({});
const customValues = ref<Record<string, string>>({});
const errors = ref<Record<string, string>>({});
const step = ref(0);
const fields = computed(() => visibleFields(card.value, values.value));
const current = computed(() => fields.value[step.value]);
const activeFields = computed(() => current.value ? [current.value] : []);
const lastStep = computed(() => step.value === fields.value.length - 1);
const bodyHeight = computed(() => {
  const field = current.value;
  if (!field || field.type === 'text') return '120px';
  const stacked = field.options.some(option => option.description);
  return `${Math.min(400, 128 + (stacked ? field.options.length * 78 : Math.ceil(field.options.length / 2) * 74))}px`;
});
watch(() => props.request.resume_token, () => { values.value = initialValues(card.value); customValues.value = {}; errors.value = {}; step.value = 0; }, { immediate: true });
watch(() => fields.value.length, count => { step.value = Math.max(0, Math.min(step.value, count - 1)); });

function changed(key: string, event: unknown) {
  if (props.busy) return;
  const value = (event as { detail?: { value?: unknown } }).detail?.value;
  if (typeof value === 'string' || Array.isArray(value) && value.every(item => typeof item === 'string')) values.value[key] = value;
  if (card.value.fields.find(field => field.key === key)?.type === 'single_select') delete customValues.value[key];
  pruneCustom();
  if (errors.value[key]) touch(key);
}
function touch(key: string) {
  const message = validateValues(card.value, values.value, customValues.value)[key];
  if (message) errors.value[key] = message;
  else delete errors.value[key];
}
function changedCustom(key: string, event: unknown) {
  if (props.busy) return;
  const value = (event as { detail?: { value?: unknown } }).detail?.value;
  if (typeof value !== 'string') return;
  customValues.value[key] = value;
  if (value.trim() && card.value.fields.find(field => field.key === key)?.type === 'single_select') values.value[key] = '';
  pruneCustom();
  if (errors.value[key]) touch(key);
}
function pruneCustom() {
  const visible = new Set(visibleFields(card.value, values.value).map(field => field.key));
  for (const key of Object.keys(customValues.value)) if (!visible.has(key)) delete customValues.value[key];
}
function selected(key: string, value: string): boolean {
  const current = values.value[key];
  return Array.isArray(current) ? current.includes(value) : current === value;
}
function back() { if (!props.busy && step.value > 0) step.value--; }
function advance() {
  if (props.busy || !current.value) return;
  const key = current.value.key;
  const message = validateValues(card.value, values.value, customValues.value)[key];
  if (message) { errors.value[key] = message; return; }
  delete errors.value[key];
  if (!lastStep.value) step.value++;
  else submit();
}
function submit() {
  if (props.busy) return;
  const submitted = submittedValues(card.value, values.value);
  errors.value = validateValues(card.value, submitted, customValues.value);
  const first = Object.keys(errors.value)[0];
  if (first) { step.value = Math.max(0, fields.value.findIndex(field => field.key === first)); return; }
  emit('submit', { values: submitted, custom_values: submittedCustomValues(card.value, values.value, customValues.value) });
}
</script>

<template>
  <view class="human-card" role="region" aria-label="信息确认">
    <view class="card-heading"><view><text class="card-eyebrow">待你确认</text><text class="card-title">{{ card.title }}</text></view><text class="step-count" :aria-label="`第${step + 1}步，共${fields.length}步`">{{ step + 1 }}/{{ fields.length }}</text></view>
    <view class="step-track" aria-hidden="true"><view class="step-progress" :style="{ width: `${(step + 1) / fields.length * 100}%` }" /></view>
    <text v-if="error" class="server-error" role="alert">{{ error }}</text>
    <scroll-view :key="current?.key" class="card-fields" scroll-y :style="{ height: bodyHeight }">
      <view v-for="field in activeFields" :id="`human-field-${field.key}`" :key="field.key" class="form-field">
        <view class="field-label"><text>{{ field.label }}</text><text v-if="field.required" class="required" aria-label="必填">*</text><text v-else class="optional">{{ field.type === 'multi_select' ? '可多选' : '选填' }}</text></view>
        <input v-if="field.type === 'text'" :value="values[field.key]" class="field-input" :class="{ invalid: errors[field.key] }" :placeholder="field.placeholder" :maxlength="field.max_length" :disabled="busy" :aria-label="field.label" :confirm-type="lastStep ? 'done' : 'next'" @input="changed(field.key, $event)" @blur="touch(field.key)" @confirm="advance" />
        <radio-group v-else-if="field.type === 'single_select'" class="options" :class="{ stacked: field.options.some(option => option.description) }" :aria-label="field.label" @change="changed(field.key, $event)">
          <label v-for="option in field.options" :key="option.value" class="option" :class="{ selected: selected(field.key, option.value), disabled: busy }">
            <radio :value="option.value" :checked="selected(field.key, option.value)" :disabled="busy" color="#2563eb" class="choice-control" />
            <view class="option-copy"><text class="option-label">{{ option.label }}</text><text v-if="option.description" class="option-description">{{ option.description }}</text></view>
          </label>
        </radio-group>
        <checkbox-group v-else class="options" :aria-label="field.label" @change="changed(field.key, $event)">
          <label v-for="option in field.options" :key="option.value" class="option" :class="{ selected: selected(field.key, option.value), disabled: busy }">
            <checkbox :value="option.value" :checked="selected(field.key, option.value)" :disabled="busy" color="#2563eb" class="choice-control" />
            <text class="option-label">{{ option.label }}</text>
          </label>
        </checkbox-group>
        <view v-if="field.type !== 'text'" class="other-input">
          <input :value="customValues[field.key] || ''" class="field-input" :class="{ invalid: errors[field.key] }" placeholder="其他" :maxlength="160" :disabled="busy" :aria-label="`${field.label}，其他`" :confirm-type="lastStep ? 'done' : 'next'" @input="changedCustom(field.key, $event)" @blur="touch(field.key)" @confirm="advance" />
        </view>
        <text v-if="errors[field.key]" class="field-error" role="alert">{{ errors[field.key] }}</text>
      </view>
    </scroll-view>
    <view class="card-actions"><button class="cancel-button" :disabled="busy" @tap="emit('cancel')">{{ card.cancel_label }}</button><button class="back-button" :disabled="busy || step === 0" @tap="back">上一步</button><button class="submit-button" :disabled="busy" @tap="advance">{{ busy ? '提交中…' : lastStep ? card.submit_label : '下一步' }}</button></view>
  </view>
</template>

<style scoped>
.human-card { background: var(--surface); border: 1px solid #bdcff1; border-radius: 18px; margin-bottom: 14px; overflow: hidden; }
.card-heading { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px 12px; border-bottom: 1px solid var(--border); }
.card-eyebrow { display: block; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: var(--primary); margin-bottom: 4px; }
.card-title { display: block; font-size: 16px; font-weight: 650; color: var(--ink); }.step-count { font-size: 13px; color: var(--primary); background: #f0f5ff; padding: 5px 10px; border-radius: 12px; font-variant-numeric: tabular-nums; }
.step-track { height: 3px; background: #edf2fb; }.step-progress { height: 100%; background: var(--primary); }
.card-fields { max-height: 33vh; }.form-field { padding: 16px 18px 0; }.form-field:last-child { padding-bottom: 16px; }
.field-label { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; margin-bottom: 8px; color: var(--ink); }.required { color: var(--error); }.optional { font-size: 11px; font-weight: 400; color: var(--muted); }
.field-input { box-sizing: border-box; width: 100%; height: 44px; border: 1px solid var(--border); border-radius: 10px; padding: 0 12px; background: var(--background); font-size: 16px; color: var(--ink); }.field-input:focus-within { border-color: var(--primary); }.field-input.invalid { border-color: var(--error); }
.other-input { margin-top: 10px; }
.options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }.options.stacked { grid-template-columns: 1fr; }
.option { display: flex; gap: 6px; align-items: center; min-height: 44px; padding: 10px 8px; border: 1px solid var(--border); border-radius: 10px; cursor: pointer; }.option.selected { border-color: #adc5f5; background: #f0f5ff; }.option.disabled { opacity: .6; cursor: default; }.choice-control { flex-shrink: 0; transform: scale(.8); transform-origin: center; margin: -3px; }
.option-copy { min-width: 0; }.option-label { display: block; font-size: 13px; line-height: 1.5; color: var(--ink); overflow-wrap: anywhere; }.option-description { display: block; font-size: 12px; line-height: 1.6; color: var(--muted); margin-top: 2px; overflow-wrap: anywhere; }
.field-error, .server-error { display: block; color: var(--error); font-size: 12px; line-height: 1.6; margin-top: 6px; }.server-error { padding: 8px 18px 0; }
.card-actions { display: flex; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--border); }.cancel-button, .back-button, .submit-button { margin: 0; min-height: 44px; padding: 0 14px; border-radius: 11px; font-size: 14px; line-height: 44px; cursor: pointer; }.cancel-button::after, .back-button::after, .submit-button::after { border: none; }.cancel-button { background: transparent; color: var(--muted); padding-left: 4px; padding-right: 10px; }.back-button { background: var(--surface); color: var(--ink); border: 1px solid var(--border); }.submit-button { flex: 1; background: var(--primary); color: white; }.cancel-button[disabled], .back-button[disabled], .submit-button[disabled] { opacity: .5; }
@media (max-height: 700px) { .card-fields { max-height: 28vh; }.card-heading { padding-top: 10px; padding-bottom: 8px; } }
</style>
