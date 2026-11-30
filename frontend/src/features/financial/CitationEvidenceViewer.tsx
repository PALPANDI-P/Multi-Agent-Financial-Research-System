import { useState } from 'react'
import { describeError } from '../../api/client'
import { Alert, Button, Card, CardBody, CardHeader, EmptyState, SkeletonRows } from '../../components'
import { listCitations } from '../../api/financial'

export interface CitationEvidenceViewerProps {
  workspaceId: string
}

export function CitationEvidenceViewer({ workspaceId }: CitationEvidenceViewerProps) {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<{ message: string; code: string } | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const response = await listCitations(workspaceId, { limit: 100 })
      setItems(response.items ?? [])
    } catch (caught) {
      const described = describeError(caught)
      setError(described)
    } finally {
      setLoading(false)
    }
  }

  return (
    <Card>
      <CardHeader
        title="Citations & evidence"
        description="Browse citations and source evidence for this workspace."
        actions={
          <Button variant="secondary" size="sm" onClick={() => void load()}>
            Load citations
          </Button>
        }
      />
      <CardBody className="flex flex-col gap-3">
        {error ? (
          <Alert tone="danger" title="Citation error" code={error.code}>
            {error.message}
          </Alert>
        ) : null}

        {loading ? <SkeletonRows rows={4} /> : null}

        {!loading && items.length === 0 ? (
          <EmptyState title="No citations loaded" description="Click Load citations to fetch evidence." />
        ) : null}

        {items.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {items.map((item, index) => (
              <li
                key={index}
                className="rounded-card border border-line bg-surface p-3 text-caption text-ink-muted"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-ink">
                    <span className="font-mono text-ink-subtle">[{index + 1}]</span>{' '}
                    {String(item.document_title ?? item.title ?? item.document_id ?? 'Citation')}
                  </span>
                  {item.page ? (
                    <span className="text-xs text-ink-subtle">Page {String(item.page)}</span>
                  ) : null}
                </div>
                {typeof item.content === 'string' ? (
                  <p className="mt-1 text-ink">{item.content}</p>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </CardBody>
    </Card>
  )
}


