import React from 'react'

export type ContainerMeasure = 'fluid' | 'form' | 'reading'

const MEASURE_CLASSES: Record<ContainerMeasure, string> = {
  fluid: 'w-full',
  form: 'w-full max-w-3xl',
  reading: 'w-full max-w-2xl',
}

export interface PageContainerProps {
  measure?: ContainerMeasure
  className?: string
  children: React.ReactNode
}

export const PageContainer: React.FC<PageContainerProps> = ({
  measure = 'fluid',
  className = '',
  children,
}) => (
  <div className={`min-w-0 space-y-5 ${MEASURE_CLASSES[measure]} ${className}`}>{children}</div>
)

export interface SplitWorkspaceProps {
  listPane: React.ReactNode
  detailPane?: React.ReactNode
  inspectorPane?: React.ReactNode
  hideListWhenDetailOnNarrow?: boolean
  className?: string
}

export const SplitWorkspace: React.FC<SplitWorkspaceProps> = ({
  listPane,
  detailPane,
  inspectorPane,
  hideListWhenDetailOnNarrow = true,
  className = '',
}) => {
  const hasDetail = Boolean(detailPane)
  const hasInspector = Boolean(inspectorPane)

  const gridCols = !hasDetail
    ? 'grid-cols-1'
    : hasInspector
      ? 'grid-cols-1 lg:grid-cols-[minmax(320px,400px)_minmax(0,1fr)] xl:grid-cols-[minmax(320px,380px)_minmax(0,1fr)_280px]'
      : 'grid-cols-1 lg:grid-cols-[minmax(320px,420px)_minmax(0,1fr)]'

  return (
    <div className={`grid min-w-0 gap-4 ${gridCols} ${className}`}>
      <section className={hasDetail && hideListWhenDetailOnNarrow ? 'hidden lg:block min-w-0' : 'min-w-0'}>
        {listPane}
      </section>
      {hasDetail && <section className="min-w-0">{detailPane}</section>}
      {hasInspector && <aside className="min-w-0">{inspectorPane}</aside>}
    </div>
  )
}
