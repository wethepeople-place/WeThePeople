import { Navigate, useLocation, useParams } from 'react-router-dom';

export default function LegacyDiscussionRedirect({ reply = false }: { reply?: boolean }) {
  const { postId } = useParams();
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  if (postId) {
    if (!/^[1-9]\d*$/.test(postId)) return <Navigate to="/" replace />;
    return <Navigate to={`/?post=${postId}${reply ? '&comments=1' : ''}`} replace />;
  }
  if (params.get('view') === 'proposals' || params.get('compose') === 'proposal') {
    return <Navigate to={{ pathname: '/proposals', search }} replace />;
  }
  const videoId = params.get('video');
  if (videoId) return <Navigate to={`/watch/${encodeURIComponent(videoId)}?comments=1`} replace />;
  return <Navigate to={{ pathname: '/', search }} replace />;
}
