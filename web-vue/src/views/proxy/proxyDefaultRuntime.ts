import { computed, ref, type Ref } from 'vue'

import {
  proxyApi,
  type ProxyGroup,
  type ProxyReference,
  type ProxyTestTone,
  type ProxyView,
} from '@/api/proxy'
import { useConfirmDialog } from '@/composables/useConfirmDialog'
import { usePageQuery } from '@/composables/usePageQuery'
import type { usePageRuntime } from '@/composables/usePageRuntime'
import { useToast } from '@/composables/useToast'
import { errorMessage, prefixedErrorMessage } from '@/lib/errorMessage'
import {
  proxyGroupOptions as buildProxyGroupOptions,
  toDefaultProxyMode,
  toFallbackProxyMode,
  type DefaultProxyMode,
  type FallbackProxyMode,
} from '@/views/proxy/proxyView'

type ProxyDefaultRuntimeOptions = {
  runtime: ReturnType<typeof usePageRuntime>
  requestKey: string
  groups: Ref<ProxyGroup[]>
  testingKey: Ref<string>
  updateGroups: (groups: ProxyGroup[]) => void
}

export const DEFAULT_TEST_KEY = '__default__'

export const FALLBACK_TEST_KEY = '__fallback__'

type EgressSlot = 'default' | 'fallback'
type EgressTestDisplay = {
  key: string
  label: string
  tone: ProxyTestTone
  detail: string
}

function firstSelectValue(value: string | string[]) {
  return Array.isArray(value) ? value[0] : value
}

function referenceKey(reference: ProxyReference | null) {
  if (!reference) return 'off'
  return `${reference.mode}|${reference.group_id}|${reference.url}`
}

export function useProxyDefaultRuntime(options: ProxyDefaultRuntimeOptions) {
  const toast = useToast()
  const confirmDialog = useConfirmDialog()
  const loading = ref(false)
  const savingDefaultProxy = ref(false)
  const defaultProxyMode = ref<DefaultProxyMode>('direct')
  const selectedDefaultProxyGroupId = ref('')
  const defaultCustomProxyInput = ref('')
  const fallbackProxyMode = ref<FallbackProxyMode>('off')
  const selectedFallbackProxyGroupId = ref('')
  const fallbackCustomProxyInput = ref('')
  const currentView = ref<ProxyView | null>(null)
  const testResults = ref<Record<EgressSlot, EgressTestDisplay | null>>({ default: null, fallback: null })

  const proxyDataQuery = usePageQuery({
    runtime: options.runtime,
    key: options.requestKey,
    loading,
    errorMessage: '加载代理配置失败',
  })

  const defaultProxyGroupOptions = computed(() => (
    buildProxyGroupOptions(options.groups.value, selectedDefaultProxyGroupId.value)
  ))

  const fallbackProxyGroupOptions = computed(() => (
    buildProxyGroupOptions(options.groups.value, selectedFallbackProxyGroupId.value)
  ))

  function testKey(reference: ProxyReference | null) {
    const key = referenceKey(reference)
    if (reference?.mode !== 'group') return key
    const group = options.groups.value.find(item => item.id === reference.group_id)
    return JSON.stringify([key, group?.enabled, group?.nodes.map(node => [node.id, node.url, node.enabled])])
  }

  function canTest(reference: ProxyReference | null) {
    if (reference?.mode === 'direct') return true
    if (reference?.mode === 'custom') return !!reference.url && !reference.url.startsWith('profile:')
    return !!reference?.group_id
  }

  const egressCards = computed(() => (['default', 'fallback'] as const).map((slot) => {
    const reference = slot === 'default' ? defaultProxyReference() : fallbackProxyReference()
    const savedReference = slot === 'default' ? currentView.value?.default_reference : currentView.value?.fallback_reference
    const result = testResults.value[slot]
    return {
      slot,
      label: slot === 'default' ? '默认出口' : '备用出口',
      effective: slot === 'default' ? currentView.value?.effective_default : currentView.value?.effective_fallback,
      draft: currentView.value !== null && referenceKey(reference) !== referenceKey(savedReference ?? null),
      canTest: canTest(reference),
      result: result?.key === testKey(reference) ? result : null,
    }
  }))

  const isDefaultProxyDirty = computed(() => {
    const view = currentView.value
    if (!view) return false
    return (
      referenceKey(defaultProxyReference()) !== referenceKey(view.default_reference)
      || referenceKey(fallbackProxyReference()) !== referenceKey(view.fallback_reference)
    )
  })

  function defaultProxyReference(): ProxyReference {
    if (defaultProxyMode.value === 'direct') {
      return { mode: 'direct', group_id: '', url: '' }
    }
    if (defaultProxyMode.value === 'group') {
      return { mode: 'group', group_id: selectedDefaultProxyGroupId.value, url: '' }
    }
    return { mode: 'custom', group_id: '', url: defaultCustomProxyInput.value.trim() }
  }

  function fallbackProxyReference(): ProxyReference | null {
    if (fallbackProxyMode.value === 'off') return null
    if (fallbackProxyMode.value === 'direct') {
      return { mode: 'direct', group_id: '', url: '' }
    }
    if (fallbackProxyMode.value === 'group') {
      return { mode: 'group', group_id: selectedFallbackProxyGroupId.value, url: '' }
    }
    return { mode: 'custom', group_id: '', url: fallbackCustomProxyInput.value.trim() }
  }

  function syncDefaultProxyControls(reference: ProxyReference) {
    defaultProxyMode.value = reference.mode
    selectedDefaultProxyGroupId.value = reference.mode === 'group' ? reference.group_id : ''
    defaultCustomProxyInput.value = reference.mode === 'custom' ? reference.url : ''
  }

  function syncFallbackProxyControls(reference: ProxyReference | null) {
    fallbackProxyMode.value = reference?.mode || 'off'
    selectedFallbackProxyGroupId.value = reference?.mode === 'group' ? reference.group_id : ''
    fallbackCustomProxyInput.value = reference?.mode === 'custom' ? reference.url : ''
  }

  function setDefaultProxyMode(mode: string | string[]) {
    defaultProxyMode.value = toDefaultProxyMode(mode)
  }

  function setFallbackProxyMode(mode: string | string[]) {
    fallbackProxyMode.value = toFallbackProxyMode(mode)
  }

  function selectDefaultProxyGroup(groupId: string | string[]) {
    selectedDefaultProxyGroupId.value = String(firstSelectValue(groupId) || '').trim()
    defaultProxyMode.value = 'group'
  }

  function selectFallbackProxyGroup(groupId: string | string[]) {
    selectedFallbackProxyGroupId.value = String(firstSelectValue(groupId) || '').trim()
    fallbackProxyMode.value = 'group'
  }

  function setDefaultCustomProxyInput(value: string) {
    defaultCustomProxyInput.value = String(value || '').trim()
    defaultProxyMode.value = 'custom'
  }

  function setFallbackCustomProxyInput(value: string) {
    fallbackCustomProxyInput.value = String(value || '').trim()
    fallbackProxyMode.value = 'custom'
  }

  function validateProxySelection(
    mode: DefaultProxyMode | FallbackProxyMode,
    groupId: string,
    customInput: Ref<string>,
    messages: {
      missingGroup: string
      missingCustom: string
    },
  ) {
    if (mode === 'group' && !groupId) {
      toast.warning(messages.missingGroup)
      return false
    }
    if (mode !== 'custom') return true

    const value = customInput.value.trim()
    if (!value) {
      toast.warning(messages.missingCustom)
      return false
    }
    return true
  }

  async function loadData() {
    await proxyDataQuery.run(
      () => proxyApi.getView(),
      {
        apply: (view) => {
          currentView.value = view
          options.updateGroups(view.groups)
          syncDefaultProxyControls(view.default_reference)
          syncFallbackProxyControls(view.fallback_reference)
        },
        onError: (message) => {
          toast.error(message)
        },
      },
    )
  }

  async function saveDefaultProxy() {
    if (!currentView.value) {
      toast.warning('配置尚未加载完成')
      return
    }
    if (!validateProxySelection(
      defaultProxyMode.value,
      selectedDefaultProxyGroupId.value,
      defaultCustomProxyInput,
      {
        missingGroup: '请选择默认出口代理组',
        missingCustom: '请填写自定义代理 URL',
      },
    )) return
    if (!validateProxySelection(
      fallbackProxyMode.value,
      selectedFallbackProxyGroupId.value,
      fallbackCustomProxyInput,
      {
        missingGroup: '请选择备用出口代理组',
        missingCustom: '请填写备用代理 URL',
      },
    )) return
    const confirmed = await confirmDialog.ask({
      title: '确认保存出口配置',
      message: '即将保存默认出口和备用出口配置。备用出口只在图片请求早期连接失败时重试一次，是否继续？',
      confirmText: '保存',
      cancelText: '取消',
    })
    if (!confirmed) return

    savingDefaultProxy.value = true
    try {
      const response = await proxyApi.saveDefaults({
        default_reference: defaultProxyReference(),
        fallback_reference: fallbackProxyReference(),
      })
      currentView.value = {
        ...currentView.value,
        ...response,
      }
      syncDefaultProxyControls(response.default_reference)
      syncFallbackProxyControls(response.fallback_reference)
      toast.success('出口配置已保存')
    } catch (error) {
      toast.error(prefixedErrorMessage('保存出口配置失败', error))
    } finally {
      savingDefaultProxy.value = false
    }
  }

  function setDefaultProxyDirect() {
    defaultProxyMode.value = 'direct'
    selectedDefaultProxyGroupId.value = ''
    defaultCustomProxyInput.value = ''
  }

  async function testEgress(slot: EgressSlot) {
    const reference = slot === 'default' ? defaultProxyReference() : fallbackProxyReference()
    if (!reference || !canTest(reference) || options.testingKey.value) return
    const name = slot === 'default' ? '默认出口' : '备用出口'
    const key = testKey(reference)
    const confirmed = await confirmDialog.ask({
      title: `确认测试${name}`,
      message: '将使用当前表单配置连接 ChatGPT，测试不会保存配置。',
      confirmText: '开始测试',
      cancelText: '取消',
    })
    if (!confirmed || options.testingKey.value) return

    options.testingKey.value = slot === 'default' ? DEFAULT_TEST_KEY : FALLBACK_TEST_KEY
    try {
      if (reference.mode === 'group') {
        const { summary } = await proxyApi.testGroup({ id: reference.group_id })
        testResults.value[slot] = { key, label: summary.label, tone: summary.tone, detail: summary.message }
      } else {
        const { result } = reference.mode === 'direct'
          ? await proxyApi.testDirect()
          : await proxyApi.test(reference.url)
        testResults.value[slot] = {
          key,
          tone: result.ok ? 'success' : 'danger',
          label: result.ok ? '收到上游响应' : '连接失败',
          detail: result.error || `HTTP ${result.status} · ${result.latency_ms}ms`,
        }
      }
    } catch (error) {
      testResults.value[slot] = { key, label: '测试失败', tone: 'danger', detail: errorMessage(error) }
    } finally {
      options.testingKey.value = ''
    }
  }

  function invalidate() {
    proxyDataQuery.invalidate()
  }

  return {
    loadError: proxyDataQuery.error,
    hasSnapshot: proxyDataQuery.hasSnapshot,
    loading,
    savingDefaultProxy,
    defaultProxyMode,
    selectedDefaultProxyGroupId,
    defaultCustomProxyInput,
    fallbackProxyMode,
    selectedFallbackProxyGroupId,
    fallbackCustomProxyInput,
    egressCards,
    defaultProxyGroupOptions,
    fallbackProxyGroupOptions,
    isDefaultProxyDirty,
    setDefaultProxyMode,
    setFallbackProxyMode,
    selectDefaultProxyGroup,
    selectFallbackProxyGroup,
    setDefaultCustomProxyInput,
    setFallbackCustomProxyInput,
    loadData,
    saveDefaultProxy,
    setDefaultProxyDirect,
    testEgress,
    invalidate,
  }
}
