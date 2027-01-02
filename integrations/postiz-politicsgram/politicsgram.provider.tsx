'use client';

import {
  PostComment,
  withProvider,
} from '@gitroom/frontend/components/new-launch/providers/high.order.provider';
import { useSettings } from '@gitroom/frontend/components/launches/helpers/use.values';
import { PoliticsGramDto } from '@gitroom/nestjs-libraries/dtos/posts/providers-settings/politicsgram.dto';
import { Input } from '@gitroom/react/form/input';

const SettingsComponent = () => {
  const form = useSettings();

  return (
    <>
      <Input
        label="PoliticsGram issue"
        placeholder="example: economy"
        {...form.register('issueSlug')}
      />
      <Input
        label="PoliticsGram scheduled release (optional)"
        type="datetime-local"
        {...form.register('scheduledFor')}
      />
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          {...form.register('rightsConfirmed')}
        />
        <span>
          I confirm that I own this video or have permission to publish it.
        </span>
      </label>
    </>
  );
};

export default withProvider({
  postComment: PostComment.POST,
  minimumCharacters: [],
  SettingsComponent,
  CustomPreviewComponent: undefined,
  dto: PoliticsGramDto,
  maximumCharacters: 5000,
  inlineImages: false,
});
