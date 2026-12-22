import { admin } from '../../api/endpoints'
import { DocumentTable } from '../../components/DocumentTable'
import { useDocuments } from '../../state/useDocuments'

export function AdminDocumentsPage() {
  const docs = useDocuments(admin.documents)
  return (
    <div className="page">
      <header className="page-head">
        <h1>Global documents</h1>
      </header>
      <p className="muted">
        <span aria-hidden="true">🏛</span> College-wide documents. Every faculty member can search these. Faculty private
        documents are never shown here.
      </p>
      <DocumentTable
        {...docs}
        emptyText="No global documents yet."
        onUpload={admin.upload}
        onDelete={admin.removeDocument}
      />
    </div>
  )
}
