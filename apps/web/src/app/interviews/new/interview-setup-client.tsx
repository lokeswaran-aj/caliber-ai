"use client";

import { Card, Chip } from "@heroui/react";
import { useState } from "react";
import { DemoPresetBar } from "./demo-preset-bar";
import { JdSection } from "./jd-section";
import { ResumeSection } from "./resume-section";

export function InterviewSetupClient() {
  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [selectedJdId, setSelectedJdId] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <DemoPresetBar
        onApplied={(result) => {
          setSelectedResumeId(result.resume.id);
          setSelectedJdId(result.job_description.id);
        }}
      />

      <ResumeSection
        selectedResumeId={selectedResumeId}
        onSelectResume={setSelectedResumeId}
      />

      <JdSection selectedJdId={selectedJdId} onSelectJd={setSelectedJdId} />

      <Card variant="secondary">
        <Card.Header className="flex-row items-center justify-between gap-3">
          <div>
            <Card.Title>Step 3 &mdash; Generate Interview Plan</Card.Title>
            <Card.Description>
              Choose target duration (15 / 20 / 30 min) and generate a tailored
              InterviewBrief via sarvam-105b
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
