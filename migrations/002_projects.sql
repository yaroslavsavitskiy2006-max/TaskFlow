CREATE TABLE projects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name varchar(100) NOT NULL CHECK (length(btrim(name)) >= 3),
    description varchar(2000),
    owner_id uuid NOT NULL REFERENCES users(id),
    is_archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE project_members (
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id),
    role text NOT NULL CHECK (role IN ('owner','member','viewer')),
    joined_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id,user_id)
);
CREATE INDEX members_by_user ON project_members(user_id, project_id);
-- A project and its first owner are inserted together.
ALTER TABLE projects ADD CONSTRAINT project_owner_is_member
    FOREIGN KEY (id,owner_id) REFERENCES project_members(project_id,user_id)
    DEFERRABLE INITIALLY DEFERRED;
