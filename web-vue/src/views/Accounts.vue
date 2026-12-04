<template>
  <div
    class="accounts-page relative"
    :class="{
      'flex min-h-0 flex-1 flex-col': scrollAccountList,
      'min-h-0 flex-1 overflow-y-auto': isWorkspaceLayout && !scrollAccountList,
    }"
  >
    <PagePanel
      class="accounts-panel flex flex-col gap-5"
      :class="{ 'min-h-0 flex-1': scrollAccountList }"
    >
      <PanelHeader page title="账号管理">
        <template #copy><p class="mt-1 text-xs text-muted-foreground">管理账号、分组与可用额度。</p></template>
      </PanelHeader>
      <section v-if="quotaOverview" class="account-quota-overview" aria-label="图片额度概览">
        <div>
          <h2 class="ui-section-title">图片额度</h2>
          <p class="mt-1 text-xs text-muted-foreground">当前筛选 · {{ accountListTotal }} 个账号</p>
        </div>
        <dl class="grid grid-cols-2 gap-3">
          <div v-for="metric in quotaMetrics" :key="metric.label" class="min-w-0">
            <dt class="text-xs text-muted-foreground">{{ metric.label }}</dt>
            <dd class="mt-1 break-words font-semibold tabular-nums text-foreground" :class="metric.valueClass">{{ metric.value }}</dd>
          </div>
        </dl>
        <div class="min-w-0 space-y-2">
          <div v-if="accountListTotal" class="flex h-2 overflow-hidden rounded-full bg-muted" aria-hidden="true">
            <span v-for="item in quotaSegments" :key="item.key" :class="item.color" :style="{ width: (100 * item.count / accountListTotal) + '%' }" />
          </div>
          <dl class="grid grid-cols-2 gap-x-3 gap-y-2 sm:grid-cols-4">
            <div v-for="item in quotaSegments" :key="item.key" class="flex min-w-0 items-center justify-between gap-1">
              <dt class="flex items-center gap-1.5 text-xs text-muted-foreground">
                <span class="h-2 w-2 shrink-0 rounded-full" :class="item.color" aria-hidden="true" />{{ item.label }}
              </dt>
              <dd class="text-xs font-semibold tabular-nums text-foreground">{{ item.count }}</dd>
            </div>
          </dl>
        </div>
      </section>
      <div class="accounts-toolbar">
        <div class="accounts-toolbar-row accounts-toolbar-row-main">
          <FilterToolbar class="accounts-toolbar-filters" :bordered="false">
            <Input
              :model-value="keyword"
              type="text"
              placeholder="搜索账号 ID / 邮箱 / Token / 套餐 / 来源"
              block
              root-class="min-w-[14rem] flex-1 md:max-w-sm"
              @update:model-value="keyword = $event.trim()"
            />
            <GroupedSelectMenu
              v-model="statusFilter"
              :options="statusFilterOptions"
              placeholder="状态筛选"
              selected-indicator="none"
              aria-label="账号状态筛选"
            />
            <GroupedSelectMenu
              v-model="groupFilter"
              :options="groupFilterOptions"
              placeholder="账号组"
              selected-indicator="none"
              aria-label="账号组筛选"
            />
          </FilterToolbar>

          <div class="accounts-toolbar-view">
            <Checkbox
              v-if="viewMode === 'cards'"
              :model-value="allVisibleSelected"
              :indeterminate="someVisibleSelected"
              @update:model-value="toggleSelectAllVisible"
            >
              全选本页
            </Checkbox>
            <ViewModeSwitch
              :model-value="viewMode"
              list-label="列表视图"
              cards-label="卡片视图"
              @update:model-value="setViewMode"
            />
          </div>
        </div>

        <div class="accounts-toolbar-row accounts-toolbar-row-actions">
          <div class="accounts-toolbar-action-cluster">
            <FilterToolbar class="accounts-toolbar-group accounts-toolbar-group-ops" :bordered="false" gap="tight">
              <Button
                size="sm"
                variant="outline"
                :root-class="accountToolbarButtonClass"
                :disabled="accountGroupsLoading"
                @click="openAccountGroupsModal"
              >
                账号组管理
              </Button>
              <FloatingActionMenu
                label="导入 / 添加"
                :items="accountEntryItems"
                :disabled="importBusy || batchBusy || accountOperationBusy"
                align="left"
                :trigger-class="accountToolbarMenuClass"
                @select="handleAccountEntryAction"
              />
              <FloatingActionMenu
                label="导出"
                :items="exportMenuItems"
                :disabled="exportBusy"
                align="left"
                :trigger-class="accountToolbarMenuClass"
                @select="handleExportAction"
              />
              <FloatingActionMenu
                :label="batchMenuLabel"
                :items="batchMenuItems"
                :disabled="batchBusy || accountOperationBusy || accountAllTotal === 0"
                align="left"
                :trigger-class="accountToolbarMenuClass"
                @select="handleBatchAction"
              />
            </FilterToolbar>
          </div>

          <FilterToolbar class="accounts-toolbar-group accounts-toolbar-group-refresh" :bordered="false" gap="tight">
            <Button
              size="sm"
              variant="outline"
              :root-class="accountToolbarSecondaryClass"
              :disabled="loading"
              @click="loadData"
            >
              刷新列表
            </Button>
          </FilterToolbar>
        </div>
      </div>

      <div v-if="listError && hasListSnapshot" class="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:bg-amber-950/30 dark:text-amber-200" role="status">
        刷新失败，当前保留上次数据。{{ listError }}
      </div>
      <StateBlock v-if="listError && !hasListSnapshot" title="账号加载失败" :description="listError">
        <Button variant="outline" root-class="mt-4" :loading="loading" @click="loadData">重新加载</Button>
      </StateBlock>
      <PageLoadingState
        v-else-if="viewMode === 'cards' && loading && visibleAccounts.length === 0"
        title="正在加载账号"
        description="读取账号列表、分组和分页状态。"
      />

      <TableShell
        v-else-if="viewMode === 'list'"
        :scroll-mode="scrollAccountList ? 'contained' : 'page'"
        sticky-header
        unframed
        :loading="loading && visibleAccounts.length === 0"
        loading-title="正在加载账号"
        loading-description="读取账号列表、分组和分页状态。"
        :show-empty="!loading && visibleAccounts.length === 0"
        :empty-colspan="10"
        :scroll-class="scrollAccountList ? 'max-h-none' : ''"
        table-class="min-w-[980px] w-full"
        head-class="tracking-[0.16em]"
      >
        <template #head>
          <tr>
              <th class="lux-table-selection">
                <Checkbox
                  aria-label="全选当前页账号"
                  :model-value="allVisibleSelected"
                  :indeterminate="someVisibleSelected"
                  @update:model-value="toggleSelectAllVisible"
                />
              </th>
              <th class="py-2.5 pr-5">AT / RT</th>
              <th class="py-2.5 pr-5">来源 / 套餐</th>
              <th class="py-2.5 pr-5">状态</th>
              <th class="py-2.5 pr-5">账户信息</th>
              <th class="py-2.5 pr-5">创建时间</th>
              <th class="py-2.5 pr-5">图片额度</th>
              <th class="py-2.5 pr-5">恢复时间</th>
              <th class="py-2.5 pr-5">成功 / 失败</th>
              <th class="py-2.5 pr-3 text-right">操作</th>
          </tr>
        </template>
        <template #empty>
                <EmptyState
                  plain
                  title="暂无账号数据"
                  description="可以先用 OAuth 登录已有账号，也可以导入 Access Token、Session JSON 或账号 JSON 文件。"
                />
        </template>
        <AccountTableRow
              v-for="item in visibleAccounts"
              :key="item.id"
              :item="item"
              :selected="isSelected(item.id)"
              :syncing="syncingAccountIds.has(item.id)"
              :refreshing-access-token="refreshingAccessTokenAccountIds.has(item.id)"
              :busy="batchBusy || accountOperationBusy"
              :status-detail-card-class="accountStatusDetailCardClass"
              :status-detail-text="accountStatusDetailText"
              @toggle-select="toggleSelect"
              @copy-credential="copyAccountCredential"
              @edit="openEditModal"
              @test="openAccountTest"
              @toggle-enabled="toggleEnabled"
              @sync-account="syncAccount"
              @refresh-access-token="refreshAccessToken"
              @reauthorize="openOAuthReauthorization"
              @remove="removeAccount"
            />
      </TableShell>

      <div
        v-else
        class="accounts-card-results motion-stagger scrollbar-slim grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3"
        :class="scrollAccountList ? 'accounts-card-results--contained min-h-0 flex-1 overflow-y-auto' : ''"
      >
        <div v-if="!loading && visibleAccounts.length === 0" class="col-span-full">
          <EmptyState
            plain
            title="暂无账号数据"
            description="可以先用 OAuth 登录已有账号，也可以导入 Access Token、Session JSON 或账号 JSON 文件。"
          />
        </div>

        <AccountGridCard
          v-for="item in visibleAccounts"
          :key="`${item.id}-card`"
          :item="item"
          :selected="isSelected(item.id)"
          :syncing="syncingAccountIds.has(item.id)"
          :refreshing-access-token="refreshingAccessTokenAccountIds.has(item.id)"
          :busy="batchBusy || accountOperationBusy"
          :status-detail-card-class="accountStatusDetailCardClass"
          :status-detail-text="accountStatusDetailText"
          @toggle-select="toggleSelect"
          @copy-credential="copyAccountCredential"
          @edit="openEditModal"
          @test="openAccountTest"
          @toggle-enabled="toggleEnabled"
          @sync-account="syncAccount"
          @refresh-access-token="refreshAccessToken"
          @reauthorize="openOAuthReauthorization"
          @remove="removeAccount"
        />
      </div>

      <ListPagination
        v-model:page="currentPage"
        v-model:page-size="pageSize"
        v-model:layout-mode="listLayoutMode"
        :total-count="accountListTotal"
        :page-size-options="pageSizeOptions"
        unit="个账号"
        :disabled="loading"
      >
        <template #summary="{ visibleCount, totalCount, unit }">
          <span>当前展示 {{ visibleCount }} / {{ totalCount }} {{ unit }}</span>
        </template>
      </ListPagination>
    </PagePanel>

    <AccountTestModal
      :open="showAccountTestModal"
      :account="accountTestAccount"
      :mode="accountTestMode"
      :model="accountTestModel"
      :prompt="accountTestPrompt"
      :model-options="accountTestModelOptions"
      :model-catalog-loading="accountTestModelCatalogLoading"
      :running="accountTestRunning"
      :result="accountTestResult"
      @close="closeAccountTest"
      @run="runAccountTest"
      @update:mode="setAccountTestMode"
      @update:model="accountTestModel = $event"
      @update:prompt="accountTestPrompt = $event"
    />

    <ModalShell
      :open="showModal"
      :aria-label="editingId ? '编辑账号' : '添加账号'"
      :z-index="120"
    >
            <ModalHeader
              :title="editingId ? '编辑账号' : '添加账号'"
              :bordered="false"
              :close-disabled="saving"
              compact
              @close="closeModal"
        />

            <ModalBody density="compact" class="space-y-3">
                <FormSection v-if="editingId" title="账号身份" surface="plain">
                  <div class="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                    <label class="text-xs">
                      <span class="ui-field-label">邮箱</span>
                      <Input :model-value="form.email || '未获取'" disabled block />
                    </label>
                    <label class="text-xs">
                      <span class="ui-field-label">管理 ID</span>
                      <Input :model-value="form.id" disabled block root-class="font-mono" />
                    </label>
                  </div>
                </FormSection>

                <FormSection title="账号凭据" surface="plain">
                  <div class="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                  <label class="block text-xs">
                    <span class="ui-field-label">AT{{ editingId ? '' : '（必填）' }}</span>
                    <textarea
                      v-model.trim="form.access_token"
                      rows="3"
                      class="ui-textarea-sm font-mono"
                      :placeholder="editingId ? '留空表示不修改' : '粘贴完整 access token'"
                      autocomplete="off"
                      spellcheck="false"
                    ></textarea>
                  </label>
                  <label class="block text-xs">
                    <span class="ui-field-label">RT（可选）</span>
                    <textarea
                      v-model.trim="form.refresh_token"
                      rows="3"
                      class="ui-textarea-sm font-mono"
                      :placeholder="editingId ? '留空表示不修改' : '粘贴 refresh token'"
                      autocomplete="off"
                      spellcheck="false"
                    ></textarea>
                  </label>
                  </div>
                </FormSection>

                <FormSection title="账号设置" surface="plain">
                  <div class="grid grid-cols-1 gap-2 md:grid-cols-2">
                    <label class="text-xs">
                      <span class="ui-field-label">套餐</span>
                      <Input
                        :model-value="form.type"
                        block
                        placeholder="留空表示未知（Free / Plus / Pro）"
                        @update:model-value="form.type = $event.trim()"
                      />
                    </label>
                    <div class="text-xs">
                      <span class="ui-field-label">来源</span>
                      <GroupedSelectMenu
                        v-model="form.source_type"
                        :options="accountSourceOptions"
                        placeholder="来源"
                        selected-indicator="none"
                        aria-label="账号来源"
                        block
                      />
                    </div>
                    <label class="text-xs">
                      <span class="ui-field-label">图片额度</span>
                      <Input
                        :model-value="form.quota"
                        type="number"
                        block
                        placeholder="留空表示未知"
                        @update:model-value="form.quota = $event.trim()"
                      />
                    </label>
                    <label class="text-xs">
                      <span class="ui-field-label">账号组</span>
                      <GroupedSelectMenu
                        v-model="form.group_id"
                        :options="accountGroupOptions"
                        :disabled="accountGroupsLoading"
                        aria-label="账号组"
                        selected-indicator="none"
                        block
                      />
                    </label>
                    <div class="space-y-2 text-xs md:col-span-2">
                      <div class="grid grid-cols-1 gap-2 md:grid-cols-[11rem_minmax(0,1fr)]">
                        <label>
                          <span class="ui-field-label">代理模式</span>
                          <GroupedSelectMenu
                            :model-value="proxyMode"
                            :options="accountProxyModeOptions"
                            aria-label="代理模式"
                            selected-indicator="none"
                            block
                            @update:model-value="setProxyMode"
                          />
                        </label>

                        <label v-if="proxyMode === 'group'">
                          <span class="ui-field-label">代理组（多节点）</span>
                          <GroupedSelectMenu
                            :model-value="selectedProxyGroupId"
                            :options="proxyGroupOptions"
                            :disabled="accountGroupsLoading"
                            aria-label="代理组"
                            selected-indicator="none"
                            block
                            @update:model-value="selectProxyGroup"
                          />
                        </label>

                        <label v-else-if="proxyMode === 'custom'">
                          <span class="ui-field-label">自定义代理</span>
                          <Input
                            :model-value="customProxyInput"
                            block
                            root-class="font-mono"
                            placeholder="http://127.0.0.1:7890"
                            @update:model-value="setCustomProxyInput"
                          />
                        </label>

                        <SurfaceBox v-else tone="muted" dashed density="compact" class="flex min-h-[3.25rem] items-center">
                          {{ proxyMode === 'direct' ? '该账号强制直连，不读取账号组或默认出口。' : '该账号不单独指定代理，会按账号组代理、默认出口顺序回退。' }}
                        </SurfaceBox>
                      </div>

                      <SurfaceBox tone="muted" density="compact" class="flex flex-wrap items-center justify-between gap-2">
                        <div class="min-w-0">
                          <span class="ui-field-label">当前代理</span>
                          <p class="mt-1 max-w-full truncate text-xs text-foreground" :title="accountProxyPreview">{{ accountProxyPreview }}</p>
                        </div>
                        <div class="flex flex-wrap items-center gap-2">
                          <Button
                            v-if="proxyMode === 'group'"
                            size="xs"
                            variant="outline"
                            root-class="min-w-24 justify-center"
                            :disabled="accountGroupsLoading"
                            @click="loadAccountGroups()"
                          >
                            {{ accountGroupsLoading ? '刷新中...' : '刷新代理组' }}
                          </Button>
                          <Button
                            v-if="proxyMode !== 'direct'"
                            size="xs"
                            variant="outline"
                            root-class="min-w-24 justify-center"
                            :disabled="proxyTesting || accountGroupsLoading"
                            @click="testAccountProxy"
                          >
                            {{ proxyTesting ? '测试中...' : '测试当前代理' }}
                          </Button>
                          <span v-else class="text-[11px] text-muted-foreground">直连模式无需测试出口</span>
                        </div>
                      </SurfaceBox>
                    </div>
                  </div>
                </FormSection>
            </ModalBody>

            <ModalFooter :bordered="false">
              <Button size="xs" variant="primary" root-class="min-w-14 justify-center" :loading="saving" @click="saveAccount">
                {{ saving ? '保存中...' : '保存' }}
              </Button>
            </ModalFooter>
    </ModalShell>

    <ModalShell
      :open="showAccountGroupsModal"
      aria-label="账号组管理"
      :z-index="130"
    >
            <ModalHeader
              title="账号组管理"
              subtitle="先创建账号组，再在账号列表勾选账号批量绑定。"
              :close-disabled="accountGroupSaving"
              compact
              @close="closeAccountGroupsModal"
            />

            <div class="grid grid-cols-1 gap-0 md:grid-cols-[18rem_1fr]">
              <div class="border-b border-border bg-muted/20 p-4 md:border-b-0 md:border-r">
                <div class="space-y-3">
                  <p class="text-sm font-medium text-foreground">
                    {{ editingAccountGroupId ? '编辑账号组' : '新建账号组' }}
                  </p>

                  <label class="block text-xs">
                    <span class="ui-field-label">账号组名称</span>
                    <Input
                      :model-value="accountGroupForm.name"
                      block
                      placeholder="高额度账号 / Codex / 手动 Token"
                      @update:model-value="accountGroupForm.name = $event.trim()"
                    />
                  </label>

                  <div class="space-y-2 text-xs">
                    <label class="block">
                      <span class="ui-field-label">默认出口</span>
                      <GroupedSelectMenu
                        :model-value="accountGroupProxyMode"
                        :options="accountProxyModeOptions"
                        aria-label="账号组默认代理模式"
                        selected-indicator="none"
                        block
                        @update:model-value="setAccountGroupProxyMode"
                      />
                    </label>

                    <label v-if="accountGroupProxyMode === 'group'" class="block">
                      <span class="ui-field-label">代理组（多节点）</span>
                      <GroupedSelectMenu
                        :model-value="selectedAccountGroupProxyGroupId"
                        :options="accountGroupProxyOptions"
                        :disabled="accountGroupsLoading"
                        aria-label="账号组默认代理组"
                        selected-indicator="none"
                        block
                        @update:model-value="selectAccountGroupProxyGroup"
                      />
                    </label>

                    <label v-else-if="accountGroupProxyMode === 'custom'" class="block">
                      <span class="ui-field-label">自定义代理</span>
                      <Input
                        :model-value="accountGroupCustomProxyInput"
                        block
                        root-class="font-mono"
                        placeholder="http://127.0.0.1:7890"
                        @update:model-value="setAccountGroupCustomProxyInput"
                      />
                    </label>

                    <SurfaceBox v-else tone="muted" dashed density="compact" class="min-h-[2.75rem]">
                      {{ accountGroupProxyMode === 'direct' ? '该账号组强制直连，组内账号不会回退默认出口。' : '账号组不单独指定代理，组内账号会继续回退默认出口。' }}
                    </SurfaceBox>

                    <SurfaceBox tone="muted" density="compact">
                      <span class="ui-field-label">当前代理</span>
                      <p class="mt-1 truncate text-xs text-foreground" :title="accountGroupProxyPreview">{{ accountGroupProxyPreview }}</p>
                    </SurfaceBox>
                  </div>

                  <SurfaceBox tag="label" density="compact" class="flex items-center gap-2">
                    <Checkbox
                      :model-value="accountGroupForm.enabled"
                      @update:model-value="accountGroupForm.enabled = Boolean($event)"
                    />
                    启用账号组
                  </SurfaceBox>

                  <label class="block text-xs">
                    <span class="ui-field-label">备注</span>
                    <textarea
                      v-model.trim="accountGroupForm.notes"
                      rows="3"
                      class="ui-textarea-sm"
                      placeholder="例如：高额度账号默认走香港代理池"
                    ></textarea>
                  </label>

                  <Button size="sm" variant="primary" root-class="w-full justify-center" :disabled="accountGroupSaving" @click="saveAccountGroup">
                    {{ accountGroupSaving ? '保存中...' : editingAccountGroupId ? '保存账号组' : '创建账号组' }}
                  </Button>
                </div>
              </div>

              <div class="max-h-[32rem] overflow-y-auto p-4">
                <StateBlock v-if="accountGroupRows.length === 0" dashed>
                  还没有账号组。先在左侧创建，比如高额度账号、Codex、手动 Token。
                </StateBlock>

                <div v-else class="space-y-2">
                  <InfoCard
                    v-for="group in accountGroupRows"
                    :key="group.id"
                    tag="article"
                    density="compact"
                  >
                    <div class="flex flex-wrap items-start justify-between gap-3">
                      <div class="min-w-0">
                        <div class="flex flex-wrap items-center gap-2">
                          <p class="font-medium text-foreground">{{ group.name }}</p>
                          <StateBadge :tone="group.enabled ? 'accent' : 'muted'" size="xs">
                            {{ group.enabled ? '启用' : '停用' }}
                          </StateBadge>
                        </div>
                        <p class="mt-1 text-xs text-muted-foreground">
                          {{ group.account_count }} 个账号 · 默认出口：{{ group.proxy_label }}
                        </p>
                        <p v-if="group.notes" class="mt-1 line-clamp-2 text-xs text-muted-foreground">{{ group.notes }}</p>
                      </div>

                      <div class="flex shrink-0 items-center gap-2">
                        <Button size="xs" variant="outline" :disabled="accountGroupSaving" @click="editAccountGroup(group.raw)">
                          编辑
                        </Button>
                        <Button size="xs" variant="outline" root-class="text-rose-600" :disabled="accountGroupSaving" @click="deleteAccountGroup(group.raw)">
                          删除
                        </Button>
                      </div>
                    </div>
                  </InfoCard>
                </div>
              </div>
            </div>
    </ModalShell>

    <ModalShell
      :open="showImportModal"
      :aria-label="oauthTarget ? '重新授权账号' : '导入账号'"
      :max-width="oauthTarget ? '38rem' : undefined"
      :z-index="120"
      :close-on-escape="!importModalBusy"
      scrollable
      @close="closeImportModal"
    >
            <ModalHeader :title="oauthTarget ? '重新授权账号' : '导入账号'" :close-disabled="importModalBusy" compact @close="closeImportModal" />

            <div class="grid grid-cols-1" :class="{ 'md:grid-cols-[15rem_1fr]': !oauthTarget }">
              <div v-if="!oauthTarget" class="flex flex-col border-b border-border bg-muted/20 p-3 md:border-b-0 md:border-r">
                <div class="space-y-1">
                  <button
                    v-for="option in importModeOptions"
                    :key="option.value"
                    type="button"
                    class="min-h-10 w-full rounded-full px-4 py-2 text-left text-sm transition-colors"
                    :class="importMode === option.value ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-card hover:text-foreground'"
                    :disabled="importModalBusy"
                    @click="setImportMode(option.value)"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <AccountImportTargetGroupField
                  v-model="importTargetGroupValue"
                  class="mt-3 border-t border-border pt-3"
                  :groups="accountGroups"
                  :loading="accountGroupsLoading"
                  :disabled="importModalBusy"
                />
              </div>

              <div class="min-w-0 p-4" :class="{ 'min-h-[clamp(26rem,55vh,42rem)]': !oauthTarget }">
                <div v-if="oauthMethod" class="space-y-4">
                  <div v-if="oauthTarget" class="flex min-w-0 flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-muted/20 p-4">
                    <div class="min-w-0">
                      <p class="text-xs text-muted-foreground">目标账号</p>
                      <p class="mt-1 break-all text-sm font-semibold text-foreground">{{ oauthTarget.display_name }}</p>
                    </div>
                    <StateBadge tone="info">{{ oauthTarget.source_plan_label }}</StateBadge>
                  </div>
                  <ImportModePanel
                    v-else
                    :title="oauthMethod === 'platform' ? 'Platform 网页授权' : 'Codex 授权'"
                    :description="oauthMethod === 'platform'
                      ? '使用旧版 Platform 网页授权，将账号导入为 Web 来源。'
                      : '在浏览器完成 Codex 授权，将账号导入为 Codex 来源。'"
                  />
                  <div v-if="oauthSuccess" class="rounded-xl bg-[hsl(var(--tone-success-bg))] p-4 text-sm text-tone-success" role="status">
                    授权已更新。分组、代理和使用记录仍保留在原账号中。
                  </div>
                  <div v-else class="space-y-4">
                    <label v-if="!oauthTarget" class="block text-xs">
                      <span class="ui-field-label">账号邮箱（可选）</span>
                      <Input
                        :model-value="oauthEmailHint"
                        type="email"
                        block
                        placeholder="name@example.com"
                        :disabled="importBusy"
                        @update:model-value="oauthEmailHint = $event.trim()"
                      />
                    </label>

                    <div class="space-y-3 rounded-xl border border-border p-4">
                      <div class="flex flex-wrap items-center justify-between gap-2">
                        <p class="ui-section-title">浏览器授权</p>
                        <span v-if="oauthAuthorizeUrl" class="text-xs tabular-nums" :class="oauthSeconds ? 'text-muted-foreground' : 'text-tone-warning'">
                          {{ oauthSeconds ? `剩余 ${oauthCountdown}` : '授权链接已过期' }}
                        </span>
                      </div>
                      <p v-if="oauthTarget" class="text-xs text-muted-foreground">请登录同一个 ChatGPT 账号，并选择原来的工作区。</p>
                      <p v-if="oauthMethod === 'codex'" class="text-xs text-muted-foreground">如需验证码，请在 OpenAI 授权页填写。</p>
                      <div class="flex flex-wrap gap-2">
                        <Button v-if="oauthAuthorizeUrl" size="sm" variant="primary" :disabled="importBusy || !oauthSeconds" @click="openOAuthAuthorizeUrl">
                          打开授权页面
                        </Button>
                        <Button v-if="oauthAuthorizeUrl" size="sm" variant="outline" :disabled="importBusy || !oauthSeconds" @click="copyOAuthAuthorizeUrl">
                          复制授权链接
                        </Button>
                        <Button size="sm" :variant="oauthAuthorizeUrl ? 'outline' : 'primary'" :disabled="importBusy" @click="startOAuthLogin">
                          {{ oauthAuthorizeUrl ? '重新生成授权链接' : importBusy ? '生成中…' : '生成授权链接' }}
                        </Button>
                      </div>
                    </div>

                    <SurfaceBox v-if="oauthAuthorizeUrl" tone="muted" density="compact" wrap>
                      <span v-if="oauthMethod === 'platform'">
                        请从本入口打开授权页，复制跳转后包含 code 和 state 的完整地址。
                      </span>
                      <span v-else>
                        登录后复制地址栏里的完整地址。回调页即使无法打开，也可以用地址完成授权。
                      </span>
                      <span v-if="oauthRedirectUriPrefix" class="block break-all">{{ oauthRedirectUriPrefix }}</span>
                    </SurfaceBox>

                    <label class="block text-xs">
                      <span class="ui-field-label">{{ oauthTarget ? '完整回调地址' : '回调地址或授权码' }}</span>
                      <textarea
                        v-model.trim="oauthCallbackText"
                        rows="3"
                        class="ui-textarea-sm font-mono"
                        autocomplete="off"
                        spellcheck="false"
                        maxlength="8192"
                        placeholder="粘贴本次授权返回的完整回调地址"
                        :disabled="importBusy || !oauthSessionId || !oauthSeconds"
                      ></textarea>
                    </label>

                    <div class="flex justify-end">
                      <Button
                        size="xs"
                        variant="primary"
                        :disabled="importBusy || !oauthSessionId || !oauthSeconds || !oauthCallbackText.trim()"
                        @click="finishOAuthLogin"
                      >
                        {{ importBusy && oauthAuthorizeUrl ? '处理中…' : oauthTarget ? '确认并更新凭据' : '完成导入' }}
                      </Button>
                    </div>
                  </div>
                  <p v-if="oauthError" class="break-words rounded-xl bg-[hsl(var(--tone-error-bg))] p-3 text-sm text-tone-error" role="alert">
                    {{ oauthError }}
                  </p>
                </div>

                <div v-else-if="importMode === 'access_token'" class="space-y-3">
                  <ImportModePanel
                    title="导入 Access Token"
                    description="支持直接粘贴，一行一个；也支持从 TXT 文件读取，一行一个。"
                  />
                  <textarea
                    v-model.trim="manualTokenText"
                    rows="10"
                    class="ui-textarea-sm font-mono"
                    placeholder="一行一个 access token"
                  ></textarea>
                  <div class="flex flex-wrap justify-end gap-2">
                    <Button size="xs" variant="outline" :disabled="importBusy" @click="openManualTokenFile">
                      读取 TXT 文件
                    </Button>
                    <Button size="xs" variant="primary" :disabled="importBusy || !manualTokenText.trim()" @click="importManualTokenText">
                      {{ importBusy ? '导入中...' : '开始导入' }}
                    </Button>
                  </div>
                </div>

                <div v-else-if="importMode === 'session_json'" class="space-y-3">
                  <ImportModePanel title="导入 Session JSON">
                    <template #description>
                      <p class="mt-1 text-xs leading-6 text-muted-foreground">
                        打开
                        <a
                          href="https://chatgpt.com/api/auth/session"
                          target="_blank"
                          rel="noopener noreferrer"
                          class="font-medium text-primary underline decoration-primary/35 underline-offset-2 hover:decoration-primary"
                        >https://chatgpt.com/api/auth/session</a>，复制完整 JSON，系统会保留其中的 AT、RT 和 ID Token；该接口通常不包含长期 RT。
                      </p>
                    </template>
                  </ImportModePanel>
                  <textarea v-model.trim="sessionJsonText" rows="12" class="ui-textarea-sm font-mono" placeholder="粘贴完整 session JSON"></textarea>
                  <div class="flex justify-end">
                    <Button size="xs" variant="primary" :disabled="importBusy || !sessionJsonText.trim()" @click="importSessionJson">
                      {{ importBusy ? '导入中...' : '开始导入' }}
                    </Button>
                  </div>
                </div>

                <div v-else-if="importMode === 'backup_json'" class="space-y-3">
                  <ImportModePanel
                    title="导入完整备份文件"
                    description="读取本系统导出的完整账号 JSON，直接恢复已保存的凭据和账号配置，不请求远程接口验证。"
                  />
                  <StateBlock dashed compact>
                    <Button size="sm" variant="outline" :disabled="importBusy" @click="openAccountFileDialog">
                      选择备份 JSON 文件
                    </Button>
                  </StateBlock>
                </div>

                <div v-else-if="importMode === 'cpa_json' || importMode === 'sub2api_json'" class="space-y-3">
                  <ImportModePanel
                    :title="importMode === 'sub2api_json' ? '导入 Sub2API JSON 文件' : '导入 CPA JSON 文件'"
                    :description="importMode === 'sub2api_json'
                      ? '读取 Sub2API 导出的 JSON 文件，提取账号凭据并同步账号信息与额度。'
                      : '从一个或多个 CPA JSON 文件提取账号凭据，并请求远程接口验证、同步账号信息与额度。'"
                  />
                  <StateBlock dashed compact>
                    <Button size="sm" variant="outline" :disabled="importBusy" @click="openAccountFileDialog">
                      选择 {{ importMode === 'sub2api_json' ? 'Sub2API' : 'CPA' }} JSON 文件
                    </Button>
                  </StateBlock>
                </div>

                <div v-else-if="importMode === 'remote_cpa'" class="space-y-3">
                  <RemoteAccountImportPanel
                    mode="cpa"
                    external-tracking
                    :target-group-id="resolvedImportTargetGroupId"
                    @busy-change="remoteImportBusy = $event"
                    @progress="updateRemoteImportProgress"
                    @started="startRemoteImportTracking"
                  />
                </div>

                <div v-else-if="importMode === 'sub2api'" class="space-y-3">
                  <RemoteAccountImportPanel
                    mode="sub2api"
                    external-tracking
                    :target-group-id="resolvedImportTargetGroupId"
                    @busy-change="remoteImportBusy = $event"
                    @progress="updateRemoteImportProgress"
                    @started="startRemoteImportTracking"
                  />
                </div>
              </div>
            </div>
    </ModalShell>

    <AccountOperationDrawer
      :open="showRefreshProgress"
      :title="refreshProgressTitle"
      :status-text="refreshProgressStatusText"
      :progress="refreshProgress"
      :percent="refreshProgressPercent"
      :events="accountOperationEvents"
      :can-stop="canStopRefreshProgress"
      :stop-requested="bulkStopRequested"
      :can-close="canCloseRefreshProgress"
      @stop="requestStopRefreshProgress"
      @close="closeRefreshProgress"
    />

    <input ref="manualTokenFileInputRef" type="file" accept=".txt,text/plain" class="hidden" @change="handleManualTokenFileChange" />
    <input ref="accountFileInputRef" type="file" accept=".json,application/json" multiple class="hidden" @change="handleAccountFileChange" />
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Button, Checkbox, EmptyState, GroupedSelectMenu, Input, TableShell, ViewModeSwitch } from '@/components/ui'
import FilterToolbar from '@/components/ai/FilterToolbar.vue'
import FloatingActionMenu from '@/components/ai/FloatingActionMenu.vue'
import FormSection from '@/components/ai/FormSection.vue'
import ImportModePanel from '@/components/ai/ImportModePanel.vue'
import InfoCard from '@/components/ai/InfoCard.vue'
import ListPagination from '@/components/ai/ListPagination.vue'
import ModalBody from '@/components/ai/ModalBody.vue'
import ModalFooter from '@/components/ai/ModalFooter.vue'
import ModalHeader from '@/components/ai/ModalHeader.vue'
import ModalShell from '@/components/ai/ModalShell.vue'
import PageLoadingState from '@/components/ai/PageLoadingState.vue'
import PagePanel from '@/components/ai/PagePanel.vue'
import PanelHeader from '@/components/ai/PanelHeader.vue'
import StateBadge from '@/components/ai/StateBadge.vue'
import StateBlock from '@/components/ai/StateBlock.vue'
import SurfaceBox from '@/components/ai/SurfaceBox.vue'
import type { Account } from '@/api/accounts'
import AccountGridCard from './accounts/AccountGridCard.vue'
import AccountImportTargetGroupField from './accounts/AccountImportTargetGroupField.vue'
import AccountOperationDrawer from './accounts/AccountOperationDrawer.vue'
import AccountTestModal from './accounts/AccountTestModal.vue'
import AccountTableRow from './accounts/AccountTableRow.vue'
import { useAccountsPage } from './accounts/useAccountsPage'
import { useListLayoutPreference } from '@/composables/useListLayoutPreference'
import { useAccountActionMenuRuntime } from './accounts/accountActionMenuRuntime'
import {
  accountGroupLabel as buildAccountGroupLabel,
  accountGroupNameMap as buildAccountGroupNameMap,
  accountProxyText,
  accountStatusDetailText as buildAccountStatusDetailText,
  buildAccountGroupRows,
  formatAccountDate,
} from './accounts/viewUtils'

defineOptions({ name: 'Accounts' })

const quotaMetrics = computed(() => {
  const overview = quotaOverview.value
  const hasFiniteQuota = overview && (overview.counts.available || overview.counts.exhausted)
  return [
    { label: '已知剩余', value: hasFiniteQuota ? overview.known_remaining.toLocaleString('zh-CN') : '—', valueClass: 'text-xl' },
    { label: '最早恢复时间', value: overview?.next_reset_at ? formatAccountDate(overview.next_reset_at) : '—', valueClass: 'text-sm' },
  ]
})
const quotaSegments = computed(() => ([
  { key: 'available', label: '有剩余', color: 'bg-[hsl(var(--tone-success-strong))]' },
  { key: 'unlimited', label: '无限', color: 'bg-primary' },
  { key: 'exhausted', label: '已用完', color: 'bg-[hsl(var(--tone-warning-strong))]' },
  { key: 'unknown', label: '未知', color: 'bg-muted-foreground/40' },
] as const).map(item => ({ ...item, count: quotaOverview.value?.counts[item.key] ?? 0 })))
const oauthCountdown = computed(() => {
  const minutes = Math.floor(oauthSeconds.value / 60)
  const seconds = oauthSeconds.value % 60
  return `${minutes}:${String(seconds).padStart(2, '0')}`
})


const RemoteAccountImportPanel = defineAsyncComponent(() => import('@/components/ai/RemoteAccountImportPanel.vue'))

const {
  listError,
  hasListSnapshot,
  loading,
  saving,
  showModal,
  showAccountTestModal,
  accountTestAccount,
  accountTestMode,
  accountTestModel,
  accountTestPrompt,
  accountTestRunning,
  accountTestResult,
  accountTestModelOptions,
  accountTestModelCatalogLoading,
  keyword,
  statusFilter,
  groupFilter,
  statusFilterOptions,
  groupFilterOptions,
  editingId,
  accounts,
  accountListTotal,
  accountAllTotal,
  quotaOverview,
  selectedCount,
  allVisibleSelected,
  someVisibleSelected,
  allMatchingSelected,
  currentPage,
  pageSize,
  pageSizeOptions,
  batchBusy,
  viewMode,
  syncingAccountIds,
  refreshingAccessTokenAccountIds,
  accountOperationBusy,
  importBusy,
  exportBusy,
  showImportModal,
  importMode,
  importModeOptions,
  importTargetGroupValue,
  oauthMethod,
  oauthEmailHint,
  oauthCallbackText,
  oauthSessionId,
  oauthAuthorizeUrl,
  oauthRedirectUriPrefix,
  oauthTarget,
  oauthError,
  oauthSuccess,
  oauthSeconds,
  openOAuthReauthorization,
  manualTokenText,
  sessionJsonText,
  accountGroups,
  proxyGroups,
  accountGroupsLoading,
  showAccountGroupsModal,
  accountGroupSaving,
  editingAccountGroupId,
  accountGroupForm,
  accountGroupOptions,
  accountGroupProxyOptions,
  bindAccountGroupOptions,
  selectedBindGroupId,
  proxyTesting,
  proxyMode,
  accountGroupProxyMode,
  accountProxyModeOptions,
  proxyGroupOptions,
  selectedProxyGroupId,
  customProxyInput,
  selectedAccountGroupProxyGroupId,
  accountGroupCustomProxyInput,
  accountProxyPreview,
  accountGroupProxyPreview,
  showRefreshProgress,
  refreshProgressTitle,
  refreshProgress,
  refreshProgressPercent,
  refreshProgressStatusText,
  canStopRefreshProgress,
  canCloseRefreshProgress,
  bulkStopRequested,
  accountOperationEvents,
  form,
  visibleAccounts,
  loadData,
  loadAccountGroups,
  setViewMode,
  isSelected,
  toggleSelect,
  clearSelection,
  selectAllMatching,
  selectAllAccounts,
  toggleSelectAllVisible,
  setImportMode,
  openImportModal,
  closeImportModal,
  testAccountProxy,
  openAccountGroupsModal,
  closeAccountGroupsModal,
  resetAccountGroupForm,
  editAccountGroup,
  saveAccountGroup,
  deleteAccountGroup,
  setProxyMode,
  selectProxyGroup,
  setCustomProxyInput,
  setAccountGroupProxyMode,
  selectAccountGroupProxyGroup,
  setAccountGroupCustomProxyInput,
  importManualTokenText,
  importTokenTextFile,
  importSessionJson,
  startOAuthLogin,
  openOAuthAuthorizeUrl,
  copyOAuthAuthorizeUrl,
  finishOAuthLogin,
  importLocalAccountFiles,
  updateRemoteImportProgress,
  startRemoteImportTracking,
  requestStopRefreshProgress,
  closeRefreshProgress,
  copyAccountCredential,
  openCreateModal,
  openEditModal,
  openAccountTest,
  closeAccountTest,
  setAccountTestMode,
  runAccountTest,
  closeModal,
  saveAccount,
  toggleEnabled,
  syncAccount,
  refreshAccessToken,
  removeAccount,
  runBulkAction,
  bindSelectedAccountsToGroup,
  exportAccounts,
} = useAccountsPage()

const { listLayoutMode, isWorkspaceLayout } = useListLayoutPreference()
const accountListViewport = window.matchMedia('(min-width: 1024px) and (min-height: 720px)')
const hasRoomForContainedAccounts = ref(accountListViewport.matches)
const scrollAccountList = computed(() => isWorkspaceLayout.value && hasRoomForContainedAccounts.value)
function updateAccountListViewport(event: MediaQueryListEvent) {
  hasRoomForContainedAccounts.value = event.matches
}
onMounted(() => accountListViewport.addEventListener('change', updateAccountListViewport))
onBeforeUnmount(() => accountListViewport.removeEventListener('change', updateAccountListViewport))

watch(
  [showModal, showImportModal, showAccountGroupsModal, showAccountTestModal],
  ([accountModalOpen, importModalOpen, groupsModalOpen, testModalOpen]) => {
    if (!accountModalOpen && !importModalOpen && !groupsModalOpen && !testModalOpen) return
    if (canCloseRefreshProgress.value) closeRefreshProgress()
  },
)

const manualTokenFileInputRef = ref<HTMLInputElement | null>(null)
const accountFileInputRef = ref<HTMLInputElement | null>(null)
const remoteImportBusy = ref(false)
const accountToolbarMenuClass = 'shrink-0 whitespace-nowrap'
const accountToolbarButtonClass = 'shrink-0 whitespace-nowrap justify-between gap-2'
const accountStatusDetailCardClass = 'w-72 account-status-detail-card'
const accountToolbarSecondaryClass = `${accountToolbarButtonClass} text-muted-foreground`
const accountSourceOptions = [
  { label: 'Web', value: 'web' },
  { label: 'Codex', value: 'codex' },
] as const
const importModalBusy = computed(() => importBusy.value || remoteImportBusy.value)
const resolvedImportTargetGroupId = computed(() => (
  importTargetGroupValue.value === '__preserve__' ? null : importTargetGroupValue.value
))

const accountGroupNameMap = computed(() => buildAccountGroupNameMap(accountGroups.value))

const accountGroupRows = computed(() => buildAccountGroupRows(accountGroups.value))

function accountGroupLabel(groupId: string | undefined) {
  return buildAccountGroupLabel(groupId, accountGroupNameMap.value)
}

function accountStatusDetailText(item: Account) {
  return buildAccountStatusDetailText(item, accountGroupLabel, accountProxyText)
}

const {
  accountEntryItems,
  exportMenuItems,
  batchMenuItems,
  batchMenuLabel,
  handleBatchAction,
  handleAccountEntryAction,
  handleExportAction,
} = useAccountActionMenuRuntime({
  selectedCount,
  accountAllTotal,
  accountMatchingTotal: accountListTotal,
  allMatchingSelected,
  accountGroupsLoading,
  bindAccountGroupOptions,
  selectedBindGroupId,
  openCreateModal,
  openImportModal,
  exportAccounts,
  runBulkAction,
  bindSelectedAccountsToGroup,
  selectAllAccounts,
  selectAllMatching,
  clearSelection,
})

function openManualTokenFile() {
  if (!manualTokenFileInputRef.value || importBusy.value) return
  manualTokenFileInputRef.value.value = ''
  manualTokenFileInputRef.value.click()
}

async function handleManualTokenFileChange(event: Event) {
  const target = event.target as HTMLInputElement | null
  const file = target?.files?.[0]
  await importTokenTextFile(file)
  if (target) target.value = ''
}

function openAccountFileDialog() {
  if (!accountFileInputRef.value || importBusy.value) return
  accountFileInputRef.value.value = ''
  accountFileInputRef.value.click()
}

async function handleAccountFileChange(event: Event) {
  const target = event.target as HTMLInputElement | null
  await importLocalAccountFiles(target?.files)
  if (target) target.value = ''
}

</script>

<style scoped>
.account-quota-overview {
  display: grid;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid hsl(var(--border));
  border-radius: 12px;
  background: hsl(var(--muted) / 0.2);
}

@media (min-width: 1120px) {
  .account-quota-overview {
    grid-template-columns: minmax(7rem, 1fr) minmax(13rem, 2fr) minmax(18rem, 3fr);
    align-items: center;
    gap: 16px;
  }
}

.accounts-toolbar {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.accounts-card-results--contained {
  max-height: min(36rem, 60dvh);
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}

@media (min-width: 1024px) {
  .accounts-card-results--contained {
    max-height: none;
  }
}

.accounts-toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.accounts-toolbar-row-main {
  justify-content: space-between;
}

.accounts-toolbar-row-actions {
  align-items: flex-start;
  justify-content: space-between;
  padding-top: 10px;
  border-top: 1px solid hsl(var(--border) / 0.62);
}

.accounts-toolbar-filters {
  min-width: min(100%, 34rem);
  flex: 1 1 34rem;
}

.accounts-toolbar-view {
  display: flex;
  min-height: 2rem;
  flex: 0 0 auto;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
}

.accounts-toolbar-group {
  min-width: 0;
}

.accounts-toolbar-action-cluster {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.accounts-toolbar-group-ops {
  flex: 0 1 auto;
}

.accounts-toolbar-group-refresh {
  margin-left: auto;
  justify-content: flex-end;
}

@media (max-width: 900px) {
  .accounts-toolbar-view {
    width: 100%;
    justify-content: flex-start;
  }

  .accounts-toolbar-group-refresh {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }
}
</style>
