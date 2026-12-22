import {
  Equals,
  IsBoolean,
  IsISO8601,
  IsOptional,
  IsString,
  Matches,
  MaxLength,
  MinLength,
} from 'class-validator';

export class PoliticsGramDto {
  @IsString()
  @MinLength(1)
  @MaxLength(100)
  @Matches(/^[a-z0-9]+(?:-[a-z0-9]+)*$/)
  issueSlug: string;

  @IsBoolean()
  @Equals(true, {
    message: 'Confirm that you own this video or have permission to publish it',
  })
  rightsConfirmed: boolean;

  @IsOptional()
  @IsISO8601()
  scheduledFor?: string;
}
