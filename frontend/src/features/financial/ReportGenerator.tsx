import { useState } from 'react'

import type { FormEvent } from 'react'

import { describeError } from '../../api/client'
import { downloadReportPdf } from '../../api/financial'

import { Alert, Button, Card, CardBody, CardHeader, Input, SkeletonText, Textarea } from '../../components'

import { useGenerateReport } from '../../hooks/useFinancial'

import type { FinancialAgentResult } from '../../api/types'

export interface ReportGeneratorProps {

  workspaceId: string

}

function pickReportText(result: FinancialAgentResult | undefined): string {

  if (!result) return ''

  const candidates = ['report', 'content', 'markdown', 'text', 'summary', 'answer']

  for (const key of candidates) {

    const value = result[key]

    if (typeof value === 'string' && value.trim()) return value

  }

  // fallback: stringify

  try {

    return JSON.stringify(result, null, 2)

  } catch {

    return ''

  }

}

export function ReportGenerator({ workspaceId }: ReportGeneratorProps) {

  const [title, setTitle] = useState('')

  const [question, setQuestion] = useState('')
  const [isDownloading, setIsDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState<unknown>(null)

  const report = useGenerateReport(workspaceId)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {

    event.preventDefault()

    try {

      await report.mutateAsync({

        ...(title.trim() ? { title: title.trim() } : {}),

        ...(question.trim() ? { question: question.trim() } : {}),

        include_metrics: true,

        include_red_flags: true,

      })

    } catch {

      // rendered below

    }

  }

  const reportText = pickReportText(report.data)

  const error = report.error ? describeError(report.error) : null

  const handleDownload = async () => {

    setIsDownloading(true)
    setDownloadError(null)

    try {

      const blob = await downloadReportPdf(workspaceId, {
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(question.trim() ? { question: question.trim() } : {}),
        include_metrics: true,
        include_red_flags: true,
      })

      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      const safeTitle = (title.trim() || 'financial-report')
        .replace(/[\\\\/:*?"<>|]+/g, '-')

      anchor.href = url
      anchor.download = `${safeTitle}.pdf`
      document.body.appendChild(anchor)
      anchor.click()
      document.body.removeChild(anchor)

      window.setTimeout(() => URL.revokeObjectURL(url), 1000)

    } catch (error) {

      setDownloadError(error)

    } finally {

      setIsDownloading(false)

    }

  }

  return (

    <Card>

      <CardHeader title="Report generation" description="Generate a downloadable research report." />

      <CardBody className="flex flex-col gap-3">

        <form onSubmit={handleSubmit} className="flex flex-col gap-3">

          <Input label="Title (optional)" id="report-title" value={title} onChange={(event) => setTitle(event.target.value)} />

          <Textarea

            label="Question / scope (optional)"

            id="report-question"

            value={question}

            onChange={(event) => setQuestion(event.target.value)}

            rows={3}

          />

          <div>

            <Button type="submit" loading={report.isPending} loadingLabel="Generating...">

              Generate report

            </Button>

          </div>

        </form>

        {error ? (

          <Alert tone="danger" title="Report generation failed" code={error.code}>

            {error.message}

          </Alert>

        ) : null}

        {downloadError ? (
          <Alert tone="danger" title="PDF download failed" code={describeError(downloadError).code}>
            {describeError(downloadError).message}
          </Alert>
        ) : null}

        {report.isPending ? <SkeletonText lines={8} /> : null}

        {report.data && !report.isPending ? (

          <div className="flex flex-col gap-3">

            <Textarea label="Generated report" id="report-output" readOnly value={reportText} rows={12} />

            <div>

              <Button onClick={handleDownload} loading={isDownloading} loadingLabel="Downloading PDF...">Download PDF</Button>

            </div>

          </div>

        ) : null}

      </CardBody>

    </Card>

  )

}

