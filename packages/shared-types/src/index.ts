/**
 * Shared TypeScript types between frontend and backend.
 *
 * Generated from OpenAPI: `make openapi-codegen`
 * Hand-written types below for early Phase 1 development.
 */

export type Role =
  | "super_admin"
  | "admin"
  | "dean"
  | "dept_head"
  | "teacher"
  | "student"
  | "viewer";

export type User = {
  id: number;
  full_name: string;
  role: Role;
  group_id: number | null;
  department_id: number | null;
  faculty_id: number | null;
  photo_url: string | null;
  is_active: boolean;
  synced_at: string;
};

export type RecognitionEvent = {
  id: string;
  user_id: number;
  full_name: string;
  role: Role;
  seen_at: string;
  camera_id: number;
  confidence: number;
  snapshot_url: string | null;
};

export type TodayPresenceItem = {
  user_id: number;
  full_name: string;
  role: Role;
  first_seen: string;
  last_seen: string;
  event_count: number;
};

export type Faculty = {
  id: number;
  name_uz: string;
  name_ru: string | null;
  name_en: string | null;
  code: string | null;
};

export type Department = {
  id: number;
  faculty_id: number;
  name_uz: string;
  code: string | null;
};

export type Group = {
  id: number;
  department_id: number;
  name: string;
  year: number | null;
  academic_year: string | null;
};

export type Camera = {
  id: number;
  name: string;
  location: string;
  rtsp_url: string;
  status: "active" | "offline" | "maintenance" | "disabled";
  last_seen: string | null;
};

export type ApiError = {
  detail: string;
  code?: string;
};
