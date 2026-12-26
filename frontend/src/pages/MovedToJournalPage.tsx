import StatusPage from '../components/StatusPage';

export default function MovedToJournalPage() {
  return (
    <StatusPage
      title="The Influence Journal is unavailable"
      message="Explore the civic feed for public records and community updates."
      actions={[{ label: 'Open the civic feed', primary: true, to: '/' }]}
    />
  );
}
