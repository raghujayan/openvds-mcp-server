# Validation Enforcement: Demo-Safe Phased Rollout

## Executive Summary

**Timeline**: 5 phases over 6 weeks
**Critical Constraint**: **ZERO BREAKING CHANGES before Friday demo**
**Strategy**: Foundation first, enforcement later, feature flags everywhere

---

## Phase 0: Foundation (Pre-Friday Demo) - 2 Days

### Goal
Build the foundation WITHOUT ENFORCEMENT - everything in advisory mode with feature flags. Safe to deploy before Friday.

### What Gets Built
```
src/validation/
├── __init__.py
├── models.py          # Data models only
├── config.py          # Configuration with feature flags
├── gates/
│   ├── __init__.py
│   └── base.py        # Abstract base class only
└── utils.py           # Shared utilities
```

### Implementation (2 Days)

**Day 1 (Thursday):**
- [ ] Create `src/validation/models.py`
  - `CheckSeverity` enum
  - `ValidationCheck` model
  - `ValidationResult` model
  - `Warning` model
  - NO execution logic, just data structures

- [ ] Create `src/validation/config.py`
  ```python
  class ValidationConfig:
      # ALL features OFF by default
      tier1_enabled: bool = False
      tier2_enabled: bool = False
      tier3_enabled: bool = False
      enforcement_mode: str = "advisory"  # advisory | strict
      auto_retry_enabled: bool = False
  ```

**Day 2 (Friday Morning - BEFORE DEMO):**
- [ ] Create `src/validation/gates/base.py`
  - Abstract `BaseValidator` class
  - Interface definitions only

- [ ] Unit tests for models and config
  - Test data structure validation
  - Test config loading from env

- [ ] Deploy to dev with ALL features OFF
  ```bash
  VALIDATION_TIER1_ENABLED=false
  VALIDATION_TIER2_ENABLED=false
  VALIDATION_TIER3_ENABLED=false
  VALIDATION_ENFORCEMENT_MODE=advisory
  ```

### Success Criteria for Friday Demo
- ✅ Code merged to main
- ✅ Deployed to dev environment
- ✅ ALL validation features disabled (no behavior change)
- ✅ Zero impact on existing functionality
- ✅ Demo runs perfectly as before

**Rollback**: Simply delete the `src/validation/` directory if needed. No code uses it yet.

---

## Phase 1: Coordinate Validation (Post-Demo, Week 1) - 5 Days

### Goal
Implement coordinate bounds validation with auto-retry. Start enforcement in dev only.

### What Gets Built
- PreExecutionValidator with coordinate checking
- AutoRetryManager with suggestion engine
- Simplified orchestrator
- Integration with MCP server (feature-flagged)

### Implementation

**Monday (Post-Demo):**
- [ ] Create `src/validation/errors.py`
  - `ValidationError` base class
  - `CoordinateOutOfBoundsError` with suggestions
  - `SurveyNotFoundError`

- [ ] Create `src/validation/gates/pre_execution.py`
  - Coordinate bounds validation only
  - Survey existence check
  - Generate suggestions for invalid coordinates

**Tuesday:**
- [ ] Create `src/validation/retry/suggestion_engine.py`
  - `apply_suggestion()` - correct parameters
  - Confidence scoring
  - Focus on coordinate corrections

- [ ] Create `src/validation/retry/manager.py`
  - `should_retry()` logic
  - `generate_correction()`
  - Max retries = 1 (hard limit)

**Wednesday:**
- [ ] Create `src/validation/orchestrator.py`
  - Simplified version - Tier 1 only
  - Execute tool if validation passes
  - Auto-retry on coordinate errors
  - Pass through if validation disabled

- [ ] Integration with `src/openvds_mcp_server.py`
  - Feature-flagged wrapper
  - Only applied if `VALIDATION_TIER1_ENABLED=true`
  - Graceful fallback on errors

**Thursday:**
- [ ] Comprehensive testing
  - Unit tests for coordinate validation
  - Unit tests for retry logic
  - Integration test: out-of-bounds → retry → success
  - Integration test: validation disabled → pass through

**Friday:**
- [ ] Deploy to dev with Tier 1 ENABLED
  ```bash
  VALIDATION_TIER1_ENABLED=true
  VALIDATION_AUTO_RETRY=true
  VALIDATION_MAX_RETRIES=1
  VALIDATION_ENFORCEMENT_MODE=strict
  ```

- [ ] Monitor for 24 hours
  - Track validation failure rate
  - Track auto-retry success rate
  - Collect false positive examples

### Success Criteria
- ✅ All out-of-bounds coordinates caught or corrected
- ✅ Auto-retry success rate > 80%
- ✅ Performance overhead < 100ms
- ✅ Zero false positives in dev testing

### Rollback Plan
```bash
# Instant rollback - disable enforcement
docker-compose exec openvds-mcp sh -c 'export VALIDATION_TIER1_ENABLED=false'
docker-compose restart openvds-mcp
```

**Rollback Triggers**:
- False positive rate > 5%
- Auto-retry success rate < 60%
- Any unhandled exceptions

---

## Phase 2: Data Integrity (Post-Demo, Week 2) - 5 Days

### Goal
Add post-execution validation for NaN/Inf/null detection. Keep it conservative.

### What Gets Built
- PostExecutionValidator (Tier 2)
- Integration with orchestrator
- Testing with synthetic bad data

### Implementation

**Monday:**
- [ ] Create `src/validation/gates/post_execution.py`
  - NaN detection (fail if > 5%)
  - Inf detection (fail immediately)
  - Null field detection
  - Statistical bounds validation (mean/std sanity checks)

**Tuesday:**
- [ ] Update `src/validation/errors.py`
  - `DataIntegrityError` with diagnostics
  - `StatisticalAnomalyError`
  - NOT retryable (data issue, not parameter issue)

- [ ] Update orchestrator to run Tier 2
  - Run after tool execution
  - No retry on Tier 2 failures
  - Skip if Tier 1 failed (fail fast)

**Wednesday-Thursday:**
- [ ] Testing with real seismic data
  - Test with known-good VDS files
  - Test with synthetic bad data (NaN/Inf arrays)
  - Integration tests for Tier 1 + Tier 2
  - Performance testing (overhead should be < 150ms)

**Friday:**
- [ ] Deploy to staging with Tier 2 ENABLED
  ```bash
  VALIDATION_TIER2_ENABLED=true
  VALIDATION_MAX_NAN_PERCENTAGE=5.0
  VALIDATION_EXTREME_VALUE_THRESHOLD=1e10
  ```

- [ ] Burn-in period: 1 week before production

### Success Criteria
- ✅ All NaN/Inf data caught before returning to user
- ✅ Zero false positives (extensive testing required)
- ✅ Performance overhead < 200ms total (Tier 1 + Tier 2)
- ✅ Clear error messages with diagnostics

### Rollback Plan
```bash
# Disable Tier 2 only (keep Tier 1)
docker-compose exec openvds-mcp sh -c 'export VALIDATION_TIER2_ENABLED=false'
docker-compose restart openvds-mcp
```

---

## Phase 3: Advisory Checks (Post-Demo, Week 3) - 3 Days

### Goal
Add helpful warnings that don't fail requests. Low risk, high value.

### What Gets Built
- AdvisoryValidator (Tier 3)
- Performance recommendations
- Best practice suggestions
- UI integration for warnings

### Implementation

**Monday:**
- [ ] Create `src/validation/gates/advisory.py`
  - Performance warnings (large volumes without decimation)
  - Best practice suggestions
  - Data quality warnings (low std, high outliers)
  - **NEVER fails requests** - warnings only

**Tuesday:**
- [ ] Update orchestrator to run Tier 3
  - Always runs (even if Tier 1/2 pass)
  - Collects warnings
  - Includes in response metadata

- [ ] UI integration
  - Update `CollapsibleValidationReport.tsx` to show warnings
  - Color-code by severity
  - Collapsible by default

**Wednesday:**
- [ ] Testing and deployment
  - Test warning generation
  - Deploy to dev/staging
  - Collect user feedback

### Success Criteria
- ✅ Helpful warnings displayed in UI
- ✅ Zero request failures from advisory checks
- ✅ User feedback is positive

---

## Phase 4: Telemetry & Monitoring (Post-Demo, Week 4) - 3 Days

### Goal
Add comprehensive observability to understand validation behavior in production.

### What Gets Built
- Telemetry collection
- Metrics export
- Grafana dashboard
- Alerting rules

### Implementation

**Monday:**
- [ ] Create `src/validation/telemetry.py`
  - `ValidationMetrics` class
  - Track runs, failures, retries by tier
  - Execution time tracking
  - Prometheus-compatible export

**Tuesday:**
- [ ] Add telemetry to orchestrator
  - Log all validation events
  - Include tool name, arguments, result
  - Export metrics endpoint: `/validation/metrics`

**Wednesday:**
- [ ] Set up monitoring
  - Grafana dashboard with all metrics
  - Alert rules (failure rate, performance degradation)
  - Daily validation report

### Success Criteria
- ✅ All validation events tracked
- ✅ Dashboard shows real-time metrics
- ✅ Alerts fire correctly

---

## Phase 5: Production Rollout (Post-Demo, Week 5-6) - 10 Days

### Goal
Gradual production deployment with canary releases and full monitoring.

### Implementation

**Week 5:**
- [ ] Production preparation
  - Security review
  - Performance testing under load
  - Documentation complete
  - Runbook for on-call

**Week 6:**
- [ ] Canary deployment (10% of traffic)
  - Monitor error rates, performance
  - Collect user feedback
  - Fix any issues found

- [ ] Gradual rollout
  - 10% → 25% → 50% → 100%
  - 24 hours between each step
  - Automated rollback if issues detected

### Success Criteria
- ✅ 100% of traffic on validated system
- ✅ Error rate < 5%
- ✅ Performance overhead < 250ms
- ✅ User satisfaction maintained

---

## Feature Flag Configuration

All phases controlled by environment variables:

```bash
# .env.validation

# Overall mode (advisory = log only, strict = enforce)
VALIDATION_ENFORCEMENT_MODE=advisory  # Phase 0-1: advisory, Phase 1+: strict

# Tier enablement (independent flags)
VALIDATION_TIER1_ENABLED=false        # Phase 0: false, Phase 1+: true
VALIDATION_TIER2_ENABLED=false        # Phase 0-1: false, Phase 2+: true
VALIDATION_TIER3_ENABLED=false        # Phase 0-2: false, Phase 3+: true

# Auto-retry (safe to enable once Tier 1 tested)
VALIDATION_AUTO_RETRY=false           # Phase 0-1: false, Phase 1+: true
VALIDATION_MAX_RETRIES=1              # Never > 1 (prevent infinite loops)

# Thresholds (tune based on real data)
VALIDATION_MAX_NAN_PERCENTAGE=5.0
VALIDATION_EXTREME_VALUE_THRESHOLD=1e10
```

### Deployment Matrix

| Phase | Tier 1 | Tier 2 | Tier 3 | Auto-Retry | Mode | Environment |
|-------|--------|--------|--------|------------|------|-------------|
| 0 (Pre-Friday) | ❌ | ❌ | ❌ | ❌ | advisory | dev |
| 1 (Week 1) | ✅ | ❌ | ❌ | ✅ | strict | dev |
| 2 (Week 2) | ✅ | ✅ | ❌ | ✅ | strict | staging |
| 3 (Week 3) | ✅ | ✅ | ✅ | ✅ | strict | staging |
| 4 (Week 4) | ✅ | ✅ | ✅ | ✅ | strict | staging |
| 5 (Week 5-6) | ✅ | ✅ | ✅ | ✅ | strict | production |

---

## Risk Mitigation: Pre-Friday Safety

### Critical Rules for Phase 0
1. **NO enforcement logic** - only data structures
2. **ALL feature flags OFF** - no behavior changes
3. **NO MCP server integration** - validation code is isolated
4. **Tests only** - prove the models work, don't use them yet

### Verification Before Friday Demo
```bash
# 1. Verify all flags are OFF
docker-compose exec openvds-mcp env | grep VALIDATION
# Should show all false/disabled

# 2. Verify no validation code is executed
docker-compose logs openvds-mcp | grep -i validation
# Should be empty or minimal

# 3. Test existing functionality
# Run through demo script - should work exactly as before
```

### Emergency Rollback (If Something Goes Wrong)
```bash
# Nuclear option: Remove all validation code
git checkout HEAD~1  # Revert to before validation PR
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

---

## Testing Strategy Per Phase

### Phase 0 (Pre-Friday)
- Unit tests for models (data structure validation)
- Unit tests for config loading
- **NO integration tests** (nothing integrated yet)
- **Quick run**: < 30 seconds

### Phase 1 (Week 1)
- Unit tests for coordinate validation
- Unit tests for retry logic
- Integration test: full request flow with validation
- Performance test: overhead < 100ms
- **Run time**: ~5 minutes

### Phase 2 (Week 2)
- Unit tests for data integrity checks
- Integration tests for Tier 1 + Tier 2
- Tests with synthetic bad data
- Performance test: overhead < 200ms
- **Run time**: ~10 minutes

### Phase 3 (Week 3)
- Unit tests for advisory checks
- UI integration tests
- User acceptance testing
- **Run time**: ~15 minutes

### Phase 4 (Week 4)
- Telemetry collection tests
- Metrics export tests
- Load testing (sustained metrics collection)
- **Run time**: ~20 minutes

### Phase 5 (Week 5-6)
- Full system tests
- Canary deployment validation
- Production smoke tests
- **Run time**: ~30 minutes

---

## Daily Checklist (Phase 0 - Pre-Friday)

### Thursday
- [ ] Morning: Create models.py and config.py
- [ ] Afternoon: Write unit tests
- [ ] Evening: Code review and merge to feature branch
- [ ] **Deployment**: NO (wait for Friday morning)

### Friday Morning (BEFORE DEMO)
- [ ] 8:00 AM: Create base.py
- [ ] 9:00 AM: Run full test suite
- [ ] 10:00 AM: Merge to main (if tests pass)
- [ ] 11:00 AM: Deploy to dev with ALL FLAGS OFF
- [ ] 11:30 AM: Verify demo still works
- [ ] 12:00 PM: **FREEZE** (no more changes before demo)

### Friday Afternoon (AFTER DEMO)
- [ ] Celebrate successful demo! 🎉
- [ ] Review Phase 0 implementation
- [ ] Plan Phase 1 work for next week
- [ ] Create detailed tickets for Phase 1

---

## Communication Plan

### Before Friday Demo
**Message**: "Building validation infrastructure (disabled). Zero impact on demo."

### After Demo (When Enabling Phase 1)
**Message**: "Coordinate validation now active in dev. Auto-retry enabled to minimize errors."

### Phase 2+
**Message**: "Data integrity checks added. Protects against corrupted data returns."

---

## Success Metrics (Overall)

### Pre-Friday (Phase 0)
- ✅ Code merged without breaking anything
- ✅ Demo runs perfectly
- ✅ Team confidence high

### Post-Friday (Phases 1-5)
- ✅ Zero data hallucination in production
- ✅ Auto-retry success rate > 85%
- ✅ Performance overhead < 250ms
- ✅ User-facing error rate reduced by 80%
- ✅ System uptime > 99.9%

---

## Next Steps

1. **NOW**: Review and approve this phased plan
2. **Thursday**: Start Phase 0 implementation (models + config)
3. **Friday Morning**: Complete Phase 0, deploy with flags OFF
4. **Friday Demo**: Run demo successfully ✅
5. **Next Monday**: Start Phase 1 (coordinate validation)

**Question for you**: Does this phased approach work for your Friday demo timeline? Any adjustments needed?
