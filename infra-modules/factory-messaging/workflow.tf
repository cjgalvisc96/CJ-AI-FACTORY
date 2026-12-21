# The per-use-case workflow, generated rather than hand-written so every stage has exactly the
# same shape:   agent task (waitForTaskToken)  ->  gate (waitForTaskToken)  ->  routing choice
#
# Gates always run. Whether a gate needs a human is not decided here: the approval service
# answers the gate from the autonomy matrix in Verified Permissions (AUTO / NOTIFY / APPROVAL /
# DISABLED), so changing autonomy never means changing this state machine.
locals {
  stages = [
    { name = "intake", role = "intake", state = "Intake" },
    { name = "spec", role = "spec", state = "Spec" },
    { name = "implement", role = "coding", state = "Implement" },
    { name = "verify", role = "verification", state = "Verify" },
    # Tech review: the release worker's Git identity watches for a developer's merge.
    { name = "review", role = "release", state = "Review" },
  ]
  stage_state = { for s in local.stages : s.name => s.state }

  retry = [{
    ErrorEquals     = ["Factory.Retryable", "States.Timeout"]
    IntervalSeconds = 15
    MaxAttempts     = 2
    BackoffRate     = 2
  }]

  # The tech review waits for a person. Each attempt watches for less than the task timeout and
  # then asks to be retried, so the wait is bounded by the same window a gate may stay open.
  review_retry = [{
    ErrorEquals     = ["Factory.Retryable", "States.Timeout"]
    IntervalSeconds = 15
    MaxAttempts     = ceil(var.gate_timeout_seconds / var.review_window_seconds)
    BackoffRate     = 1
  }]

  # A human can interrupt a running agent (feedback at any stage): the approval service fails
  # the in-flight task with Factory.Interrupted and the workflow asks it where to go next.
  catch = [
    { ErrorEquals = ["Factory.Interrupted"], ResultPath = "$.error", Next = "Interrupted" },
    { ErrorEquals = ["States.ALL"], ResultPath = "$.error", Next = "NotifyFailed" },
  ]

  # Go-back routing shared by every gate: an explicit target stage wins, otherwise rework the
  # stage that was just gated.
  rework_choices = [for s in local.stages : {
    And = [
      { Variable = "$.gate.decision", StringEquals = "rework" },
      { Variable = "$.gate.targetStage", IsPresent = true },
      { Variable = "$.gate.targetStage", StringEquals = s.name },
    ]
    Next = s.state
  }]

  stage_states = merge([for i, s in local.stages : {
    (s.state) = {
      Type     = "Task"
      Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
      Parameters = {
        QueueUrl = aws_sqs_queue.this["agent-tasks-${s.role}"].url
        MessageBody = {
          "taskToken.$"    = "$$.Task.Token"
          "executionArn.$" = "$$.Execution.Id"
          "enteredAt.$"    = "$$.State.EnteredTime"
          "useCaseId.$"    = "$.useCaseId"
          "tenantId.$"     = "$.tenantId"
          stage            = s.name
          "feedback.$"     = "$.gate"
        }
      }
      HeartbeatSeconds = var.agent_heartbeat_seconds
      TimeoutSeconds   = var.agent_timeout_seconds
      ResultPath       = "$.results.${s.name}"
      Retry            = s.name == "review" ? local.review_retry : local.retry
      Catch            = local.catch
      Next             = "${s.state}Gate"
    }
    "${s.state}Gate" = {
      Type     = "Task"
      Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
      Parameters = {
        QueueUrl = aws_sqs_queue.this["approval-requests"].url
        MessageBody = {
          "taskToken.$"    = "$$.Task.Token"
          "executionArn.$" = "$$.Execution.Id"
          "enteredAt.$"    = "$$.State.EnteredTime"
          "useCaseId.$"    = "$.useCaseId"
          "tenantId.$"     = "$.tenantId"
          stage            = s.name
          environment      = "factory"
          "result.$"       = "$.results.${s.name}"
        }
      }
      TimeoutSeconds = var.gate_timeout_seconds
      ResultPath     = "$.gate"
      Catch          = local.catch
      Next           = "${s.state}Route"
    }
    "${s.state}Route" = {
      Type = "Choice"
      Choices = concat(
        [{ Variable = "$.gate.decision", StringEquals = "approved", Next = i + 1 < length(local.stages) ? local.stages[i + 1].state : "Release" }],
        local.rework_choices,
        [{ Variable = "$.gate.decision", StringEquals = "rework", Next = s.state }],
      )
      Default = "NotifyRejected"
    }
  }]...)

  definition = {
    Comment = "CJ AI Factory: one execution per use case"
    StartAt = "Intake"
    States = merge(local.stage_states, {
      Interrupted = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
        Parameters = {
          QueueUrl = aws_sqs_queue.this["approval-requests"].url
          MessageBody = {
            "taskToken.$"    = "$$.Task.Token"
            "executionArn.$" = "$$.Execution.Id"
            "enteredAt.$"    = "$$.State.EnteredTime"
            "useCaseId.$"    = "$.useCaseId"
            "tenantId.$"     = "$.tenantId"
            stage            = "interrupt"
            environment      = "factory"
            "result.$"       = "$.error"
          }
        }
        TimeoutSeconds = var.gate_timeout_seconds
        ResultPath     = "$.gate"
        Catch          = [{ ErrorEquals = ["States.ALL"], ResultPath = "$.error", Next = "NotifyFailed" }]
        Next           = "InterruptRoute"
      }
      InterruptRoute = {
        Type    = "Choice"
        Choices = local.rework_choices
        Default = "NotifyRejected"
      }

      # Environments are promoted strictly one after another with the same image digest.
      Release = {
        Type           = "Map"
        ItemsPath      = "$.environments"
        MaxConcurrency = 1
        Parameters = {
          "useCaseId.$"   = "$.useCaseId"
          "tenantId.$"    = "$.tenantId"
          "environment.$" = "$$.Map.Item.Value"
          "verify.$"      = "$.results.verify"
        }
        ResultPath = "$.results.release"
        # A refused release gate is a decision, not a failure.
        Catch = concat(
          [{ ErrorEquals = ["Factory.ReleaseRefused"], ResultPath = "$.error", Next = "NotifyRejected" }],
          local.catch,
        )
        Next = "Monitoring"
        Iterator = {
          StartAt = "ReleaseGate"
          States = {
            ReleaseGate = {
              Type     = "Task"
              Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
              Parameters = {
                QueueUrl = aws_sqs_queue.this["approval-requests"].url
                MessageBody = {
                  "taskToken.$"    = "$$.Task.Token"
                  "executionArn.$" = "$$.Execution.Id"
                  "enteredAt.$"    = "$$.State.EnteredTime"
                  "useCaseId.$"    = "$.useCaseId"
                  "tenantId.$"     = "$.tenantId"
                  stage            = "release"
                  "environment.$"  = "$.environment"
                  "result.$"       = "$.verify"
                }
              }
              TimeoutSeconds = var.gate_timeout_seconds
              ResultPath     = "$.gate"
              Next           = "ReleaseRoute"
            }
            ReleaseRoute = {
              Type    = "Choice"
              Choices = [{ Variable = "$.gate.decision", StringEquals = "approved", Next = "Deploy" }]
              Default = "ReleaseRefused"
            }
            ReleaseRefused = {
              Type  = "Fail"
              Error = "Factory.ReleaseRefused"
              Cause = "The release gate was not approved"
            }
            Deploy = {
              Type     = "Task"
              Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
              Parameters = {
                QueueUrl = aws_sqs_queue.this["agent-tasks-release"].url
                MessageBody = {
                  "taskToken.$"    = "$$.Task.Token"
                  "executionArn.$" = "$$.Execution.Id"
                  "enteredAt.$"    = "$$.State.EnteredTime"
                  "useCaseId.$"    = "$.useCaseId"
                  "tenantId.$"     = "$.tenantId"
                  stage            = "release"
                  "environment.$"  = "$.environment"
                  "feedback.$"     = "$.gate"
                }
              }
              HeartbeatSeconds = var.agent_heartbeat_seconds
              TimeoutSeconds   = var.agent_timeout_seconds
              Retry            = local.retry
              End              = true
            }
          }
        }
      }

      Monitoring = {
        Type     = "Task"
        Resource = "arn:aws:states:::events:putEvents"
        Parameters = {
          Entries = [{
            EventBusName = aws_cloudwatch_event_bus.this.name
            Source       = "factory.workflow"
            DetailType   = "usecase.monitoring"
            "Detail.$"   = "$"
          }]
        }
        ResultPath = null
        End        = true
      }
      NotifyRejected = {
        Type     = "Task"
        Resource = "arn:aws:states:::events:putEvents"
        Parameters = {
          Entries = [{
            EventBusName = aws_cloudwatch_event_bus.this.name
            Source       = "factory.workflow"
            DetailType   = "usecase.rejected"
            "Detail.$"   = "$"
          }]
        }
        ResultPath = null
        Next       = "Rejected"
      }
      Rejected = { Type = "Succeed" }
      NotifyFailed = {
        Type     = "Task"
        Resource = "arn:aws:states:::events:putEvents"
        Parameters = {
          Entries = [{
            EventBusName = aws_cloudwatch_event_bus.this.name
            Source       = "factory.workflow"
            DetailType   = "usecase.failed"
            "Detail.$"   = "$"
          }]
        }
        ResultPath = null
        Next       = "Failed"
      }
      Failed = { Type = "Fail", Error = "Factory.UseCaseFailed", Cause = "See the use case timeline" }
    })
  }
}
