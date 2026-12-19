import { OfficerWorkQueuePage, type OfficerWorkQueueContentProps } from './OfficerWorkQueuePage'

export function OfficerPriorityQueuePage({ onOpenCase }: OfficerWorkQueueContentProps) {
  return <OfficerWorkQueuePage onOpenCase={onOpenCase} initialViewMode="priority_queue" />
}
