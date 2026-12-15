import { Bookmark, MessageCircle, ThumbsDown, ThumbsUp } from 'lucide-react';

import ShareButton from './ShareButton';

type Props = {
  contentType: 'video' | 'post' | 'official update';
  likeCount: number;
  dislikeCount: number;
  commentCount: number;
  liked: boolean;
  disliked: boolean;
  saved: boolean;
  likeBusy?: boolean;
  dislikeBusy?: boolean;
  saveBusy?: boolean;
  onLike: () => void;
  onDislike: () => void;
  onComments: () => void;
  onSave: () => void;
  shareUrl: string;
  shareTitle: string;
  shareText: string;
};

const actionClass = 'inline-flex min-h-12 min-w-0 flex-1 touch-manipulation items-center justify-center gap-1 rounded-lg border border-[#334155] bg-[#0D131F] px-1 text-xs font-semibold text-[#CBD5E1] shadow-sm outline-none hover:border-[#64748B] hover:bg-[#1D2433] hover:text-white focus-visible:ring-2 focus-visible:ring-[#38BDF8] md:min-h-11 md:flex-none md:gap-1.5 md:px-3';

export default function FeedActionBar({
  contentType,
  likeCount,
  dislikeCount,
  commentCount,
  liked,
  disliked,
  saved,
  likeBusy = false,
  dislikeBusy = false,
  saveBusy = false,
  onLike,
  onDislike,
  onComments,
  onSave,
  shareUrl,
  shareTitle,
  shareText,
}: Props) {
  const actionLabel = contentType === 'video' ? 'Video actions' : contentType === 'post' ? 'Post actions' : 'Official update actions';

  return <div className="flex w-full flex-nowrap items-center justify-start gap-1 md:flex-wrap md:gap-2" aria-label={actionLabel}>
    <button type="button" disabled={likeBusy} onClick={onLike} aria-label={`${liked ? 'Unlike' : 'Like'} ${contentType}, ${likeCount} likes`} className={`${actionClass} ${liked ? 'border-[#F5B800] bg-[#F5B800]/10 text-[#F8C21A]' : ''}`}><ThumbsUp className={`h-5 w-5 shrink-0 md:h-4 md:w-4 ${liked ? 'fill-current' : ''}`} /><span className="hidden md:inline">Like</span><span>{likeCount}</span></button>
    <button type="button" disabled={dislikeBusy} onClick={onDislike} aria-label={`${disliked ? 'Remove dislike from' : 'Dislike'} ${contentType}, ${dislikeCount} dislikes`} className={`${actionClass} ${disliked ? 'border-[#F87171] bg-[#7F1D1D]/20 text-[#FCA5A5]' : ''}`}><ThumbsDown className={`h-5 w-5 shrink-0 md:h-4 md:w-4 ${disliked ? 'fill-current' : ''}`} /><span className="hidden md:inline">Dislike</span><span>{dislikeCount}</span></button>
    <button type="button" onClick={onComments} aria-label={`Comments, ${commentCount}`} aria-pressed={commentCount > 0} className={`${actionClass} ${commentCount > 0 ? '!border-[#F5B800] !bg-[#F5B800] !text-[#080E1A] hover:!border-[#FFCA28] hover:!bg-[#FFCA28] hover:!text-[#080E1A]' : ''}`}><MessageCircle className={`h-5 w-5 shrink-0 md:h-4 md:w-4 ${commentCount > 0 ? 'fill-current' : ''}`} /><span className="hidden md:inline">Comments</span><span>{commentCount}</span></button>
    <button type="button" disabled={saveBusy} onClick={onSave} aria-label={saved ? `Remove ${contentType} from saved` : `Save ${contentType}`} className={`${actionClass} ${saved ? 'border-[#38BDF8] bg-[#0C4A6E]/20 text-[#7DD3FC]' : ''}`}><Bookmark className={`h-5 w-5 shrink-0 md:h-4 md:w-4 ${saved ? 'fill-current' : ''}`} /><span className="hidden md:inline">{saved ? 'Saved' : 'Save'}</span></button>
    <ShareButton feedAction ariaLabel={`Share this ${contentType}`} url={shareUrl} title={shareTitle} text={shareText} />
  </div>;
}



