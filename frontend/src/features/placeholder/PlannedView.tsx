import type { Icon } from "@phosphor-icons/react"

import { EmptyState } from "@/components/common/EmptyState"
import { PageHeader } from "@/components/common/PageHeader"

/** Temporary view for screens whose milestone hasn't landed yet. */
export function PlannedView({ title, icon: IconCmp, summary }: { title: string; icon: Icon; summary: string }) {
  return (
    <div className="flex h-full flex-col">
      <PageHeader title={title} />
      <div className="grid flex-1 place-items-center">
        <EmptyState icon={<IconCmp />} title={`${title} is on its way`}>
          {summary}
        </EmptyState>
      </div>
    </div>
  )
}
