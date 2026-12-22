import { DocumentTable } from '../components/DocumentTable'
import { documents } from '../api/endpoints'
import { useDocuments } from '../state/useDocuments'

export function DocumentsPage() {
  const docs = useDocuments(documents.list)
  return (
    <div className="page">
      <header className="page-head">
        <h1>My documents</h1>
      </header>
      <p className="muted">
        <span aria-hidden="true">🔒</span> Private: only you can search these. They never leave the college server.
      </p>
      <DocumentTable
        {...docs}
        emptyText="No private documents yet. Upload a PDF or DOCX to ask questions about it."
        onUpload={documents.upload}
        onDelete={documents.remove}
      />
    </div>
  )
}
