import { createHash } from 'crypto';
import dayjs from 'dayjs';
import type { Integration } from '@prisma/client';
import { AuthService } from '@gitroom/helpers/auth/auth.service';
import { PoliticsGramDto } from '@gitroom/nestjs-libraries/dtos/posts/providers-settings/politicsgram.dto';
import type {
  AuthTokenDetails,
  PendingCheckResponse,
  PostDetails,
  PostResponse,
  SocialProvider,
} from '@gitroom/nestjs-libraries/integrations/social/social.integrations.interface';
import {
  BadBody,
  SocialAbstract,
} from '@gitroom/nestjs-libraries/integrations/social.abstract';
import { makeSecureId } from '@gitroom/nestjs-libraries/services/make.secure.id';
import { ssrfSafeDispatcher } from '@gitroom/nestjs-libraries/dtos/webhooks/ssrf.safe.dispatcher';

type PoliticsGramConnection = {
  apiUrl: string;
  apiKey: string;
  postUrlTemplate: string;
};

type CreatorVideoUpload = {
  id: string;
  upload_status:
    | 'authorizing'
    | 'authorized'
    | 'uploading'
    | 'processing'
    | 'ready'
    | 'failed'
    | 'cancelled'
    | 'deleted';
  publication_status:
    | 'draft'
    | 'pending_review'
    | 'scheduled'
    | 'published'
    | 'rejected'
    | 'cancelled';
  moderation_status: 'pending' | 'reviewing' | 'approved' | 'rejected';
};

type PoliticsGramPendingData = {
  uploadId: string;
  postDbId: string;
  submitted: boolean;
};

const API_PATH = '/v1/creator/videos';

export class PoliticsGramProvider
  extends SocialAbstract
  implements SocialProvider
{
  override maxConcurrentJob = 2;
  identifier = 'politicsgram';
  name = 'PoliticsGram';
  isBetweenSteps = false;
  noRefreshBeforeCall = true;
  scopes = [] as string[];
  editor = 'normal' as const;
  dto = PoliticsGramDto;

  maxLength() {
    return 5000;
  }

  async customFields() {
    return [
      {
        key: 'apiUrl',
        label: 'PoliticsGram API origin',
        defaultValue: '',
        validation: '/^https:\\/\\/[^\\s/?#]+(?::\\d{2,5})?$/',
        type: 'text' as const,
        hint: 'HTTPS origin only; do not include /v1/creator/videos',
      },
      {
        key: 'apiKey',
        label: 'Approved creator API key',
        validation: '/^.{16,}$/',
        type: 'password' as const,
      },
      {
        key: 'postUrlTemplate',
        label: 'Published post URL template',
        defaultValue: '',
        validation: '/^https:\\/\\/[^\\s]+\\{upload_id\\}[^\\s]*$/',
        type: 'text' as const,
        hint: 'HTTPS URL containing {upload_id}; configured per environment',
      },
    ];
  }

  async generateAuthUrl() {
    const state = makeSecureId(6);
    return { url: state, codeVerifier: makeSecureId(10), state };
  }

  async authenticate(params: {
    code: string;
    codeVerifier: string;
    refresh?: string;
  }): Promise<AuthTokenDetails | string> {
    let connection: PoliticsGramConnection;
    try {
      connection = JSON.parse(
        Buffer.from(params.code, 'base64').toString('utf8')
      );
      this.assertConnection(connection);

      await this.request(connection, '/uploads', { method: 'GET' });
    } catch (error) {
      return 'Invalid PoliticsGram API origin, post URL template, or credentials';
    }

    const hostname = new URL(connection.apiUrl).hostname;
    const keyFingerprint = createHash('sha256')
      .update(connection.apiKey)
      .digest('hex')
      .slice(0, 16);

    return {
      accessToken: connection.apiKey,
      refreshToken: connection.apiKey,
      expiresIn: dayjs().add(100, 'years').unix() - dayjs().unix(),
      id: `${hostname}:${keyFingerprint}`,
      name: `PoliticsGram (${hostname})`,
      picture: '',
      username: hostname,
    };
  }

  async refreshToken(refreshToken: string): Promise<AuthTokenDetails> {
    return {
      accessToken: refreshToken,
      refreshToken,
      expiresIn: dayjs().add(100, 'years').unix() - dayjs().unix(),
      id: '',
      name: 'PoliticsGram',
      picture: '',
      username: 'politicsgram',
    };
  }

  override async checkValidity(
    posts: Array<{ path: string; thumbnail?: string; alt?: string }[]>,
    settings: PoliticsGramDto
  ): Promise<string | true> {
    if (posts.length !== 1 || posts[0]?.length !== 1) {
      return 'PoliticsGram requires exactly one video and does not support media in comments';
    }
    if (!settings?.issueSlug) {
      return 'Choose a PoliticsGram issue before publishing';
    }
    if (settings.rightsConfirmed !== true) {
      return 'Confirm that you own this video or have permission to publish it';
    }
    return true;
  }

  async post(
    id: string,
    accessToken: string,
    postDetails: PostDetails<PoliticsGramDto>[],
    integration: Integration
  ): Promise<PostResponse[]> {
    return this.postPending(id, accessToken, postDetails, integration);
  }

  async postPending(
    id: string,
    accessToken: string,
    postDetails: PostDetails<PoliticsGramDto>[],
    integration: Integration
  ): Promise<PostResponse[]> {
    if (postDetails.length !== 1) {
      throw this.userError(
        'PoliticsGram accepts one post at a time and does not support comment threads'
      );
    }

    const post = postDetails[0];
    if (post.media?.length !== 1 || post.media[0].type !== 'video') {
      throw this.userError('PoliticsGram requires exactly one video');
    }
    this.assertRemoteMediaUrl(post.media[0].path);
    if (!post.settings?.issueSlug || post.settings.rightsConfirmed !== true) {
      throw this.userError(
        'Choose an issue and confirm video rights before publishing'
      );
    }

    const connection = this.connection(integration);
    const upload = await this.request<CreatorVideoUpload>(
      connection,
      '/imports',
      {
        method: 'POST',
        body: JSON.stringify({
          client_upload_id: this.idempotencyKey(post.id),
          media_url: post.media[0].path,
          caption: post.message,
          issue_slug: post.settings.issueSlug,
          rights_confirmed: true,
          scheduled_for: post.settings.scheduledFor || null,
        }),
      }
    );

    const pendingData: PoliticsGramPendingData = {
      uploadId: upload.id,
      postDbId: post.id,
      submitted: false,
    };

    return [
      {
        id: post.id,
        postId: upload.id,
        releaseURL: '',
        status: 'pending',
        pendingData,
      },
    ];
  }

  override async checkPostStatus(
    accessToken: string,
    pendingData: PoliticsGramPendingData,
    integration: Integration
  ): Promise<PendingCheckResponse> {
    const connection = this.connection(integration);
    const upload = await this.request<CreatorVideoUpload>(
      connection,
      `/uploads/${encodeURIComponent(pendingData.uploadId)}/refresh`,
      { method: 'POST' }
    );

    if (upload.publication_status === 'published') {
      return {
        status: 'completed',
        postId: upload.id,
        releaseURL: this.releaseUrl(connection, upload.id),
      };
    }

    if (
      upload.upload_status === 'failed' ||
      upload.upload_status === 'cancelled' ||
      upload.upload_status === 'deleted'
    ) {
      throw this.userError('PoliticsGram could not process the video');
    }

    if (
      upload.publication_status === 'rejected' ||
      upload.moderation_status === 'rejected'
    ) {
      throw this.userError('PoliticsGram moderation rejected this video');
    }

    if (upload.publication_status === 'cancelled') {
      throw this.userError('The PoliticsGram publication was cancelled');
    }

    if (
      upload.upload_status === 'ready' &&
      upload.publication_status === 'draft' &&
      !pendingData.submitted
    ) {
      return { status: 'ready', pendingData };
    }

    return { status: 'pending', pendingData };
  }

  override async finalizePost(
    accessToken: string,
    pendingData: PoliticsGramPendingData,
    integration: Integration
  ): Promise<PendingCheckResponse> {
    const connection = this.connection(integration);

    // Read before mutating. If a prior submit succeeded but its response was
    // lost, this avoids submitting twice on the workflow retry.
    const current = await this.request<CreatorVideoUpload>(
      connection,
      `/uploads/${encodeURIComponent(pendingData.uploadId)}`,
      { method: 'GET' }
    );

    if (current.publication_status === 'published') {
      return {
        status: 'completed',
        postId: current.id,
        releaseURL: this.releaseUrl(connection, current.id),
      };
    }

    if (current.publication_status !== 'draft') {
      return {
        status: 'pending',
        pendingData: { ...pendingData, submitted: true },
      };
    }

    await this.request(
      connection,
      `/uploads/${encodeURIComponent(pendingData.uploadId)}/submit`,
      { method: 'POST' }
    );

    return {
      status: 'pending',
      pendingData: { ...pendingData, submitted: true },
    };
  }

  private connection(integration: Integration): PoliticsGramConnection {
    try {
      const connection = JSON.parse(
        AuthService.fixedDecryption(integration.customInstanceDetails!)
      ) as PoliticsGramConnection;
      this.assertConnection(connection);
      return connection;
    } catch {
      throw this.userError('Reconnect the PoliticsGram channel to restore its settings');
    }
  }

  private assertConnection(connection: PoliticsGramConnection) {
    const apiUrl = new URL(connection.apiUrl);
    if (
      apiUrl.protocol !== 'https:' ||
      apiUrl.username ||
      apiUrl.password ||
      apiUrl.pathname !== '/' ||
      apiUrl.search ||
      apiUrl.hash ||
      typeof connection.apiKey !== 'string' ||
      !/^[!-~]{16,}$/.test(connection.apiKey)
    ) {
      throw new Error('Invalid PoliticsGram connection');
    }

    const uploadPlaceholder = '{upload_id}';
    const placeholderValue = 'politicsgram-upload-placeholder';
    const templateParts = connection.postUrlTemplate.split(uploadPlaceholder);
    const postUrl = new URL(templateParts.join(placeholderValue));
    if (
      postUrl.protocol !== 'https:' ||
      postUrl.username ||
      postUrl.password ||
      postUrl.hash ||
      templateParts.length !== 2 ||
      !(postUrl.pathname + postUrl.search).includes(placeholderValue) ||
      postUrl.hostname.includes(placeholderValue)
    ) {
      throw new Error('Invalid PoliticsGram post URL template');
    }
  }

  private async request<T = unknown>(
    connection: PoliticsGramConnection,
    path: string,
    options: Pick<RequestInit, 'method' | 'body'>
  ): Promise<T> {
    // SocialAbstract.fetch includes raw bodies in workflow errors. The import
    // body contains a signed media URL, so this provider owns its error mapping.
    const request: RequestInit & { dispatcher: typeof ssrfSafeDispatcher } = {
      ...options,
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        'X-WTP-API-KEY': connection.apiKey,
      },
      dispatcher: ssrfSafeDispatcher,
      redirect: 'manual',
      signal: AbortSignal.timeout(15_000),
    };
    let response: Response;
    try {
      response = await fetch(
        `${new URL(connection.apiUrl).origin}${API_PATH}${path}`,
        request
      );
    } catch {
      // Do not attach the original error or cause to the workflow failure.
      throw new Error('PoliticsGram could not be reached; try again');
    }

    if (!response.ok) {
      await response.body?.cancel().catch(() => undefined);
      const status = response.status;
      if (status === 429 || status >= 500) {
        // Temporal may retry the activity. Imports use a stable idempotency
        // key, and finalizePost rereads state before a submission retry.
        throw new Error(`PoliticsGram is temporarily unavailable (HTTP ${status})`);
      }
      if (status >= 300 && status < 400) {
        throw this.userError('The PoliticsGram API redirected; check the configured origin');
      }
      if (status === 401 || status === 403) {
        throw this.userError('PoliticsGram access was denied; check the creator key and its scopes');
      }
      if (status === 409) {
        throw this.userError('The PoliticsGram request conflicts with the current upload state');
      }
      throw this.userError(`PoliticsGram rejected the request (HTTP ${status})`);
    }

    try {
      return (await response.json()) as T;
    } catch {
      throw new Error('PoliticsGram returned an invalid response; try again');
    }
  }

  private idempotencyKey(postId: string) {
    const safe = postId.replace(/[^A-Za-z0-9._:-]/g, '-').slice(0, 48);
    const stable =
      safe || createHash('sha256').update(postId).digest('hex').slice(0, 32);
    return `postiz:${stable}`;
  }

  private assertRemoteMediaUrl(value: string) {
    let mediaUrl: URL;
    try {
      mediaUrl = new URL(value);
    } catch {
      throw this.userError(
        'PoliticsGram requires a temporary public HTTPS video URL'
      );
    }
    if (
      mediaUrl.protocol !== 'https:' ||
      mediaUrl.username ||
      mediaUrl.password ||
      mediaUrl.hash
    ) {
      throw this.userError(
        'PoliticsGram requires a temporary public HTTPS video URL without embedded credentials or a fragment'
      );
    }
  }

  private releaseUrl(connection: PoliticsGramConnection, uploadId: string) {
    return connection.postUrlTemplate.replace(
      '{upload_id}',
      encodeURIComponent(uploadId)
    );
  }

  private userError(message: string) {
    return new BadBody(this.identifier, '{}', '{}', message);
  }
}
