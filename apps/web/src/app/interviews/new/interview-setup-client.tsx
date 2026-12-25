"use client";

import { Card, Chip } from "@heroui/react";
import { useState } from "react";
import { ResumeSection } from "./resume-section";

export function InterviewSetupClient() {
  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <ResumeSection
        selectedResumeId={selectedResumeId}
        onSelectResume={setSelectedResumeId}
      />

      <Card variant="secondary">
        <Card.Header className="flex-row items-center justify-between gap-3">
          <div>
            <Card.Title>Step 2 &mdash; Target Job Description</Card.Title>
            <Card.Description>
              Job URL, PDF upload, pasted text, and Demo Quick-Fill presets
            </Card.Description>
          </div>
          <Chip color="default" variant="soft" size="sm">
            Next slice
          </Chip>
        </Card.Header>
      </Card>
    </div>
  );
}
