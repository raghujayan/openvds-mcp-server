# Validation Enforcement Implementation Plan

## Overview

This plan implements the three-tier validation enforcement architecture with fail-fast gates, auto-retry mechanisms, and comprehensive data integrity checks. The rollout is designed to minimize risk while delivering immediate value.

**Timeline**: 6 weeks
**Deployment Strategy**: Development → Staging → Production
**Rollback**: All phases include automated rollback procedures

---

## Phase 1: Foundation & Coordinate Bounds (Week 1-2)

### Objectives
- Establish validation module structure
- Implement core data models and configuration
- Deploy coordinate bounds validation (Tier 1, highest impact)
- Validate auto-retry mechanism

### Files to Create

#### 1.1 Core Module Structure
```
src/validation/
├── __init__.py                 # Module exports
├── models.py                   # Pydantic models (ValidationResult, ToolResponse, etc.)
├── errors.py                   # Custom exceptions (ValidationError, CoordinateOutOfBoundsError, etc.)
├── config.py                   # ValidationConfig with from_env()
├── gates/
│   ├── __init__.py
│   ├── base.py                # BaseValidator abstract class
│   └── pre_execution.py       # PreExecutionValidator (coordinate bounds only for Phase 1)
├── retry/
│   ├── __init__.py
│   ├── manager.py             # AutoRetryManager
│   └── suggestion_engine.py  # SuggestionEngine
└── orchestrator.py            # ValidationOrchestrator (simplified for Phase 1)
```

#### 1.2 Configuration Files
- `.env.validation.example` - Template with all options documented
- `docker-compose.validation.yml` - Override file with validation environment variables
- `tests/validation/fixtures/` - Test fixtures with known VDS bounds

### Implementation Steps

**Day 1-2: Core Models**
- [ ] Create `src/validation/models.py`
  - Implement `CheckSeverity`, `ValidationCheck`, `Warning`, `ValidationResult`, `ToolCall`, `ToolResponse`
  - Add validation logic to `ValidationResult` model (`error_summary`, `suggestions` properties)

- [ ] Create `src/validation/errors.py`
  - Implement `ValidationException`, `ValidationError`, `DataIntegrityError`
  - Implement `CoordinateOutOfBoundsError` with suggestion generation
  - Implement `SurveyNotFoundError` with fuzzy matching

**Day 3-4: Configuration & Base Classes**
- [ ] Create `src/validation/config.py`
  - Implement `ValidationMode` enum
  - Implement `ValidationConfig` with all fields
  - Implement `from_env()` class method
  - Add singleton pattern: `get_config()`

- [ ] Create `src/validation/gates/base.py`
  - Implement `BaseValidator` abstract class
  - Define `validate()` interface

**Day 5-7: Coordinate Bounds Validation**
- [ ] Create `src/validation/gates/pre_execution.py`
  - Implement `PreExecutionValidator.validate()`
  - Implement `_validate_survey()` - check survey exists
  - Implement `_validate_coordinates()` - bounds checking for inline/crossline/time/depth
  - Implement coordinate suggestion generation (use median of valid range)
  - **Scope**: Only coordinate bounds, skip other validations for Phase 1

- [ ] Create `src/validation/retry/suggestion_engine.py`
  - Implement `apply_suggestion()` - correct parameters based on suggestion
  - Implement confidence calculation
  - Focus on coordinate corrections only for Phase 1

- [ ] Create `src/validation/retry/manager.py`
  - Implement `generate_correction()` - select best suggestion
  - Implement `should_retry()` - check confidence threshold
  - Track retry history

**Day 8-9: Orchestrator (Simplified)**
- [ ] Create `src/validation/orchestrator.py`
  - Implement `ValidationOrchestrator.__init__()` - initialize validators
  - Implement `execute()` method:
    - Run Tier 1 pre-execution validation
    - If failed and retryable, call AutoRetryManager
    - Execute tool
    - **Skip Tier 2/3 for Phase 1**
  - Implement `_construct_success_response()` with validation metadata

**Day 10-12: Integration & Testing**
- [ ] Modify `src/openvds_mcp_server.py`
  - Import `ValidationOrchestrator`
  - Modify `handle_tool_call()` to use orchestrator
  - Handle `ValidationError` exceptions
  - Return structured error responses

- [ ] Create unit tests:
  - `tests/validation/test_coordinate_bounds.py` - 20+ test cases
  - `tests/validation/test_retry_manager.py` - retry logic tests
  - `tests/validation/test_suggestion_engine.py` - correction tests

- [ ] Create integration test:
  - `tests/integration/test_phase1_validation.py`
  - Test: extract_inline with out-of-bounds coordinate → auto-retry → success
  - Test: compute_global_stats with invalid survey → fail without retry
  - Test: successful execution with all checks passing

**Day 13-14: Deployment & Monitoring**
- [ ] Deploy to development environment
  - Update `docker-compose.yml` with validation config
  - Set `VALIDATION_MODE=strict`
  - Enable `VALIDATION_AUTO_RETRY=true`
  - Rebuild Docker image: `docker-compose build`

- [ ] Create monitoring dashboard (basic):
  - Count validation failures by type
  - Track retry success rate
  - Monitor execution time overhead
  - Alert on validation error rate > 10%

### Testing Strategy

**Unit Tests** (Target: 80% coverage)
- All coordinate bounds scenarios (in-bounds, out-of-bounds, edge cases)
- Auto-retry logic with varying confidence levels
- Configuration loading from environment
- Exception handling and error message formatting

**Integration Tests** (Target: 5 key flows)
1. Valid request → success
2. Out-of-bounds coordinate → auto-retry → success
3. Out-of-bounds coordinate → auto-retry → still invalid → fail
4. Invalid survey → fail immediately (not retryable)
5. Disabled validation (VALIDATION_TIER1_ENABLED=false) → pass through

**Manual Testing Checklist**
- [ ] Test with UI client: trigger coordinate error, verify collapsible error report
- [ ] Test with MCP inspector: verify error response structure
- [ ] Test performance: validate overhead < 50ms for pre-execution checks
- [ ] Test Docker rebuild: ensure config changes apply correctly

### Success Metrics

- ✅ **Zero hallucinated coordinates**: All out-of-bounds coordinates rejected or auto-corrected
- ✅ **Auto-retry success rate > 80%**: Most coordinate errors auto-corrected
- ✅ **Performance overhead < 100ms**: Validation adds minimal latency
- ✅ **Test coverage > 80%**: Comprehensive test suite
- ✅ **Zero production incidents**: Stable deployment to dev environment

### Rollback Plan

**Automated Rollback Triggers**:
- Validation error rate > 25% for 5 minutes
- Auto-retry success rate < 50%
- Average execution time increase > 500ms
- Any unhandled exceptions in validation code

**Rollback Procedure**:
```bash
# 1. Disable validation enforcement
docker-compose exec openvds-mcp sh -c 'echo "VALIDATION_TIER1_ENABLED=false" >> /app/.env'
docker-compose restart openvds-mcp

# 2. Or revert to previous Docker image
docker-compose down
git checkout HEAD~1
docker-compose up -d

# 3. Monitor recovery
curl http://localhost:8080/health
```

**Rollback Decision Criteria**:
- Critical bug in validation logic causing false positives
- Performance degradation beyond acceptable limits
- Incompatibility with existing client code

### Risk Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| False positive coordinate rejections | Medium | High | Extensive unit tests with real VDS bounds; canary deployment |
| Auto-retry infinite loops | Low | Critical | Hard limit max_retries=1; timeout on retry logic |
| Performance degradation | Medium | Medium | Benchmark before/after; lazy load VDS metadata; cache bounds |
| Docker rebuild fails | Low | High | Test rebuild in dev; have rollback image ready |
| Configuration errors | Medium | Low | Validate .env on startup; fail fast with clear error messages |

---

## Phase 2: Data Integrity Checks (Week 3-4)

### Objectives
- Implement post-execution validation (Tier 2)
- Deploy NaN/Inf/null detection
- Add statistical bounds validation
- Integrate with Phase 1 coordinate validation

### Files to Create/Modify

#### 2.1 New Files
```
src/validation/gates/
└── post_execution.py          # PostExecutionValidator

tests/validation/
└── test_data_integrity.py     # Data integrity tests

tests/integration/
└── test_phase2_validation.py  # Phase 2 integration tests
```

#### 2.2 Modified Files
- `src/validation/orchestrator.py` - Enable Tier 2 validation
- `src/validation/errors.py` - Add `DataIntegrityError`, `StatisticalAnomalyError`
- `src/openvds_mcp_server.py` - Handle Tier 2 errors

### Implementation Steps

**Day 1-3: Post-Execution Validator**
- [ ] Create `src/validation/gates/post_execution.py`
  - Implement `_validate_data_integrity()`:
    - Check for NaN values (fail if > max_nan_percentage)
    - Check for Inf values (fail immediately)
    - Check for null/None values in required fields
  - Implement `_validate_statistical_bounds()`:
    - Validate mean/std within expected ranges
    - Check for extreme values (> extreme_value_threshold)
    - Verify percentile ordering (p25 < p50 < p75)
  - Implement `_validate_data_shape()`:
    - Verify array dimensions match metadata
    - Check for empty arrays
    - Validate result completeness (all expected fields present)

**Day 4-5: Error Models & Exceptions**
- [ ] Modify `src/validation/errors.py`
  - Add `DataIntegrityError`:
    - Include detected issues (NaN count, Inf count, null fields)
    - HTTP status code: 500 (server-side data issue)
  - Add `StatisticalAnomalyError`:
    - Include statistical details (mean, std, outlier count)
    - HTTP status code: 500
  - **Note**: These errors are NOT retryable (data issue, not parameter issue)

**Day 6-8: Orchestrator Integration**
- [ ] Modify `src/validation/orchestrator.py`
  - Update `execute()` method:
    - After tool execution, run Tier 2 post-execution validation
    - If failed, raise DataIntegrityError (no retry)
    - Include post-validation metadata in success response
  - Implement `_handle_data_integrity_failure()`:
    - Log error details
    - Return structured error response
    - Include diagnostic information (which fields failed, values detected)

**Day 9-11: Testing**
- [ ] Create `tests/validation/test_data_integrity.py`
  - Test NaN detection (various percentages)
  - Test Inf detection
  - Test statistical bounds validation
  - Test with synthetic bad data

- [ ] Create `tests/integration/test_phase2_validation.py`
  - Test: compute_global_stats returns NaN → fail with DataIntegrityError
  - Test: extract_window returns Inf values → fail
  - Test: valid execution → all Tier 1 & 2 checks pass
  - Test: Tier 1 fails → Tier 2 never runs (fail fast)

- [ ] Add regression tests:
  - Ensure Phase 1 coordinate validation still works
  - Ensure auto-retry still works for coordinate errors
  - Ensure no performance degradation

**Day 12-14: Deployment & Monitoring**
- [ ] Deploy to staging environment
  - Enable `VALIDATION_TIER2_ENABLED=true`
  - Set `VALIDATION_MAX_NAN_PERCENTAGE=5.0`
  - Set `VALIDATION_EXTREME_VALUE_THRESHOLD=1e10`
  - Rebuild and deploy

- [ ] Update monitoring dashboard:
  - Track Tier 2 validation failures
  - Monitor NaN/Inf detection rates
  - Alert on data integrity error rate > 5%

### Testing Strategy

**Unit Tests** (Target: 85% coverage)
- NaN detection with various percentages (0%, 1%, 5%, 10%, 100%)
- Inf detection (positive, negative, mixed)
- Statistical bounds validation (valid, invalid mean, invalid std)
- Edge cases (empty arrays, single value, all zeros)

**Integration Tests** (Target: 8 key flows)
1. Valid request → Tier 1 pass → execute → Tier 2 pass → success
2. Coordinate error → auto-retry → Tier 2 pass → success
3. Valid coordinates → execute → NaN detected → fail (no retry)
4. Valid coordinates → execute → Inf detected → fail (no retry)
5. Valid coordinates → execute → extreme values → fail
6. Disabled Tier 2 (TIER2_ENABLED=false) → skip post-execution checks
7. Invalid survey → fail at Tier 1 (never execute, never reach Tier 2)
8. All tiers disabled → pass through (legacy mode)

**Load Testing**
- Run 100 concurrent requests with validation enabled
- Verify performance overhead < 150ms
- Check for memory leaks in validation code

### Success Metrics

- ✅ **Zero corrupted data returned**: All NaN/Inf values caught
- ✅ **Tier 2 validation coverage**: All compute tools validated
- ✅ **Performance overhead < 200ms total**: Combined Tier 1 + Tier 2
- ✅ **Test coverage > 85%**: Comprehensive data integrity tests
- ✅ **Zero false positives in staging**: 1 week burn-in period

### Rollback Plan

**Automated Rollback Triggers**:
- Data integrity error rate > 10% for 10 minutes
- Performance degradation > 300ms
- False positive rate > 1% (requires manual review)

**Rollback Procedure**:
```bash
# Option 1: Disable Tier 2 only (keep Tier 1)
docker-compose exec openvds-mcp sh -c 'echo "VALIDATION_TIER2_ENABLED=false" >> /app/.env'
docker-compose restart openvds-mcp

# Option 2: Full rollback to Phase 1
git checkout phase1-tag
docker-compose down
docker-compose up -d
```

### Risk Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| False positive NaN detection | Low | High | Test with real seismic data; validate threshold settings |
| Performance overhead from array scans | Medium | Medium | Use NumPy vectorized operations; add sampling for huge arrays |
| Edge cases in statistical validation | Medium | Medium | Extensive unit tests; logging for all validation failures |
| Interaction bugs with Phase 1 | Low | High | Comprehensive integration tests; canary deployment |

---

## Phase 3: Full System Integration (Week 5-6)

### Objectives
- Complete all three validation tiers
- Implement advisory validator (Tier 3)
- Full MCP server integration
- Production deployment with comprehensive monitoring

### Files to Create/Modify

#### 3.1 New Files
```
src/validation/gates/
└── advisory.py                # AdvisoryValidator (Tier 3)

src/validation/
└── telemetry.py              # Metrics collection and logging

tests/validation/
└── test_advisory.py          # Advisory validation tests

tests/integration/
└── test_full_system.py       # End-to-end system tests

docs/
├── VALIDATION_ARCHITECTURE.md  # Architecture documentation
└── VALIDATION_TROUBLESHOOTING.md  # Common issues and solutions
```

#### 3.2 Modified Files
- `src/validation/orchestrator.py` - Enable Tier 3, add telemetry
- `src/openvds_mcp_server.py` - Complete integration, error handling
- `mcp-ui-client/backend/app/api/chat.py` - Display validation metadata
- `mcp-ui-client/frontend/src/CollapsibleValidationReport.tsx` - Show advisory warnings

### Implementation Steps

**Day 1-3: Advisory Validator (Tier 3)**
- [ ] Create `src/validation/gates/advisory.py`
  - Implement `_check_performance()`:
    - Warn if decimation_factor < 5 for large volumes
    - Warn if execution_time > 5s (suggest decimation)
  - Implement `_check_best_practices()`:
    - Recommend compute_histogram=true for data exploration
    - Suggest appropriate outlier thresholds
  - Implement `_check_data_quality()`:
    - Warn if std is very low (data might be flat)
    - Warn if detected outliers > 10% of samples
  - **Note**: All advisory checks return warnings, never fail

**Day 4-5: Telemetry & Logging**
- [ ] Create `src/validation/telemetry.py`
  - Implement `ValidationMetrics` class:
    - Count validation runs by tier and result
    - Track execution time per tier
    - Record retry attempts and success rate
  - Implement `log_validation_result()`:
    - Structured logging for all validation events
    - Include tool name, arguments, result, timing
  - Implement `export_metrics()`:
    - Prometheus-compatible metrics endpoint
    - JSON export for dashboard integration

**Day 6-8: Complete Orchestrator**
- [ ] Modify `src/validation/orchestrator.py`
  - Update `execute()` to run all three tiers:
    - Tier 1 (pre-execution) → fail fast if critical
    - Execute tool
    - Tier 2 (post-execution) → fail fast if critical
    - Tier 3 (advisory) → collect warnings only
  - Implement `_construct_success_response()`:
    - Include validation metadata from all tiers
    - Include warnings from advisory checks
    - Include retry history if applicable
    - Include execution timing breakdown
  - Add telemetry collection to all paths

**Day 9-10: MCP Server Integration**
- [ ] Modify `src/openvds_mcp_server.py`
  - Ensure all tools use ValidationOrchestrator
  - Handle all exception types:
    - `ValidationError` → HTTP 422 with suggestions
    - `DataIntegrityError` → HTTP 500 with diagnostics
    - Generic exceptions → HTTP 500 with sanitized message
  - Add `/validation/health` endpoint:
    - Return validation system status
    - Include enabled tiers, config settings
  - Add `/validation/metrics` endpoint:
    - Return telemetry data

**Day 11-12: UI Integration**
- [ ] Modify `mcp-ui-client/backend/app/api/chat.py`
  - Parse validation metadata from tool responses
  - Pass to frontend for display

- [ ] Modify `mcp-ui-client/frontend/src/CollapsibleValidationReport.tsx`
  - Display validation checks from all tiers
  - Show warnings from advisory validator
  - Display retry history if present
  - Color-code by severity (critical, warning, info)

**Day 13-14: Testing & Documentation**
- [ ] Create comprehensive test suite:
  - `tests/integration/test_full_system.py`:
    - Test all 3 tiers together
    - Test all error paths
    - Test retry with multi-tier validation
    - Test performance under load

- [ ] Create documentation:
  - `docs/VALIDATION_ARCHITECTURE.md`:
    - System overview diagram
    - Component descriptions
    - Flow diagrams for all scenarios
  - `docs/VALIDATION_TROUBLESHOOTING.md`:
    - Common validation errors and solutions
    - How to interpret validation reports
    - Debugging tips

**Day 15-16: Production Deployment**
- [ ] Deploy to production:
  - Canary deployment (10% of traffic)
  - Monitor error rates, performance, user feedback
  - Gradual rollout to 50%, then 100%

- [ ] Final monitoring setup:
  - Grafana dashboard with all metrics
  - PagerDuty alerts for critical issues
  - Daily validation report email

### Testing Strategy

**Unit Tests** (Target: 90% coverage)
- All advisory checks (performance, best practices, data quality)
- Telemetry collection and export
- Complete orchestrator logic with all tiers

**Integration Tests** (Target: 15 comprehensive flows)
1. Happy path: All tiers pass, advisory warnings returned
2. Tier 1 fail → retry → success, all other tiers run
3. Tier 1 fail → retry → fail, execution never happens
4. Tier 2 fail with NaN, advisory never runs
5. Tier 2 fail with Inf, advisory never runs
6. Advisory warnings only (no failures)
7. Multiple tools in sequence with validation
8. Disabled tiers (TIER1_ENABLED=false, etc.)
9. Different validation modes (STRICT, MODERATE, DEVELOPMENT)
10. Auto-retry disabled (VALIDATION_AUTO_RETRY=false)
11. High load scenario (100 concurrent validated requests)
12. Error recovery (validation system failure → graceful degradation)
13. Configuration hot reload
14. Telemetry export under load
15. End-to-end UI flow with validation display

**Performance Testing**
- Benchmark total validation overhead (target: < 250ms)
- Stress test: 1000 requests/minute with full validation
- Memory leak detection: 24-hour sustained load test

**Security Testing**
- Verify no sensitive data in error messages
- Test input sanitization in validation logic
- Check for injection vulnerabilities in suggestions

### Success Metrics

- ✅ **Zero hallucinated data in production**: All anti-hallucination measures active
- ✅ **System uptime > 99.9%**: Stable under production load
- ✅ **Validation overhead < 250ms**: Acceptable performance impact
- ✅ **Test coverage > 90%**: Comprehensive test coverage
- ✅ **User satisfaction**: Validation errors are clear and actionable
- ✅ **Auto-retry success rate > 85%**: Most parameter errors auto-corrected

### Rollback Plan

**Automated Rollback Triggers**:
- System error rate > 5% for 15 minutes
- Performance degradation > 500ms
- Critical bugs in validation logic

**Rollback Procedure**:
```bash
# Option 1: Disable all validation tiers
docker-compose exec openvds-mcp sh -c 'echo "VALIDATION_TIER1_ENABLED=false
VALIDATION_TIER2_ENABLED=false
VALIDATION_TIER3_ENABLED=false" >> /app/.env'
docker-compose restart openvds-mcp

# Option 2: Revert to Phase 2
git checkout phase2-tag
docker-compose down
docker-compose up -d

# Option 3: Full rollback to pre-validation
git checkout pre-validation-tag
docker-compose down
docker-compose up -d
```

**Rollback Decision Criteria**:
- Critical production incident caused by validation
- Performance degradation beyond acceptable limits
- High rate of false positives affecting user experience

### Risk Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Advisory warnings overwhelming users | Medium | Low | Configurable verbosity; collapse by default in UI |
| Telemetry performance impact | Low | Medium | Async telemetry collection; sampling for high-frequency events |
| Complex interactions between tiers | Medium | High | Comprehensive integration tests; canary deployment |
| Production incident during deployment | Low | Critical | Gradual rollout; automated rollback; 24/7 on-call |

---

## Cross-Phase Considerations

### Configuration Management

All phases use the same configuration approach:

```bash
# .env.validation
VALIDATION_MODE=strict                     # strict | moderate | development
VALIDATION_AUTO_RETRY=true                 # Enable auto-retry
VALIDATION_MAX_RETRIES=1                   # Maximum retries per request
VALIDATION_RETRY_CONFIDENCE_THRESHOLD=0.5  # Minimum confidence to retry

# Tier enablement
VALIDATION_TIER1_ENABLED=true              # Pre-execution validation
VALIDATION_TIER2_ENABLED=true              # Post-execution validation
VALIDATION_TIER3_ENABLED=true              # Advisory validation

# Tier 2 thresholds
VALIDATION_MAX_NAN_PERCENTAGE=5.0          # Max % of NaN values
VALIDATION_EXTREME_VALUE_THRESHOLD=1e10    # Extreme value threshold
VALIDATION_MIN_ARRAY_SIZE=1                # Minimum array size

# Telemetry
VALIDATION_TELEMETRY_ENABLED=true          # Enable metrics collection
VALIDATION_LOG_LEVEL=INFO                  # DEBUG | INFO | WARNING | ERROR
```

### Docker Rebuild Process

**Important**: MCP server code is baked into Docker image. All changes require rebuild:

```bash
# After any validation code changes:
docker-compose down
docker-compose build --no-cache openvds-mcp
docker-compose up -d

# Verify new code is active:
docker-compose exec openvds-mcp cat /app/src/validation/__init__.py
```

### Migration from Advisory to Enforcement

**Current State** (Pre-Phase 1):
- Advisory validation in `validation_wrapper.py`
- Results returned regardless of validation outcome
- No retry mechanism

**Phase 1 Impact**:
- Coordinate errors NOW FAIL (breaking change)
- Auto-retry softens impact (80%+ success rate expected)
- Clear error messages guide users to fix issues

**Communication Plan**:
1. Pre-deployment announcement: "Coordinate validation will be enforced in 1 week"
2. Deployment day: "Coordinate validation now active, auto-retry enabled"
3. Post-deployment support: Monitor for user confusion, provide clear guidance

### Testing Infrastructure

All phases share common test infrastructure:

```
tests/
├── conftest.py                    # Shared fixtures
├── fixtures/
│   ├── vds_metadata.json         # Known VDS bounds for testing
│   ├── synthetic_bad_data.npy    # NaN/Inf arrays
│   └── valid_tool_calls.json     # Sample valid requests
├── validation/
│   ├── test_coordinate_bounds.py
│   ├── test_data_integrity.py
│   └── test_advisory.py
├── integration/
│   ├── test_phase1_validation.py
│   ├── test_phase2_validation.py
│   └── test_full_system.py
└── performance/
    └── test_validation_overhead.py
```

**Test Execution**:
```bash
# Unit tests only (fast)
pytest tests/validation/ -v

# Integration tests (slower)
pytest tests/integration/ -v

# Full suite with coverage
pytest --cov=src/validation --cov-report=html

# Performance benchmarks
pytest tests/performance/ --benchmark-only
```

### Monitoring & Alerting

**Metrics to Track** (All Phases):
- Validation failure rate (by tier, by tool)
- Auto-retry success rate
- Execution time overhead (by tier)
- False positive rate (manual review of errors)
- User-reported issues related to validation

**Alerting Thresholds**:
- 🟡 **Warning**: Validation failure rate > 10% for 10 minutes
- 🔴 **Critical**: Validation failure rate > 25% for 5 minutes
- 🔴 **Critical**: System error rate > 5% for 5 minutes
- 🟡 **Warning**: Performance overhead > 300ms average for 15 minutes

**Grafana Dashboard**:
```
Row 1: Overview
  - Total validation runs (counter)
  - Failure rate by tier (gauge)
  - Auto-retry success rate (gauge)

Row 2: Performance
  - Validation overhead by tier (histogram)
  - Total execution time (line chart)
  - Request rate (line chart)

Row 3: Errors
  - Error rate by type (stacked area chart)
  - Top 10 most common errors (table)
  - Recent failed validations (logs panel)
```

---

## Timeline & Dependencies

```
Week 1-2: Phase 1 (Foundation & Coordinate Bounds)
  ├─ Day 1-2:   Core models (models.py, errors.py)
  ├─ Day 3-4:   Configuration & base classes
  ├─ Day 5-7:   Coordinate bounds validation
  ├─ Day 8-9:   Orchestrator (simplified)
  ├─ Day 10-12: Integration & testing
  └─ Day 13-14: Deployment to dev

Week 3-4: Phase 2 (Data Integrity Checks)
  ├─ Day 1-3:   Post-execution validator
  ├─ Day 4-5:   Error models & exceptions
  ├─ Day 6-8:   Orchestrator integration
  ├─ Day 9-11:  Testing
  └─ Day 12-14: Deployment to staging

Week 5-6: Phase 3 (Full System Integration)
  ├─ Day 1-3:   Advisory validator (Tier 3)
  ├─ Day 4-5:   Telemetry & logging
  ├─ Day 6-8:   Complete orchestrator
  ├─ Day 9-10:  MCP server integration
  ├─ Day 11-12: UI integration
  ├─ Day 13-14: Testing & documentation
  └─ Day 15-16: Production deployment
```

**Critical Path**:
1. Core models (Day 1-2) → BLOCKS all other work
2. PreExecutionValidator (Day 5-7) → BLOCKS orchestrator
3. Orchestrator (Day 8-9) → BLOCKS MCP integration
4. Phase 1 complete → BLOCKS Phase 2
5. Phase 2 complete → BLOCKS Phase 3

**Parallel Work Opportunities**:
- Testing can be written in parallel with implementation
- Documentation can be written during later testing phases
- UI integration can start during Phase 2
- Monitoring dashboard can be set up during Phase 1

---

## Success Criteria (Overall Project)

### Technical Metrics
- ✅ **Zero data hallucination**: All coordinate/data integrity issues caught
- ✅ **High auto-retry success**: > 85% of parameter errors auto-corrected
- ✅ **Low performance impact**: < 250ms total validation overhead
- ✅ **High test coverage**: > 90% code coverage
- ✅ **Stable production**: 99.9% uptime, < 5% error rate

### User Experience Metrics
- ✅ **Clear error messages**: Users can understand and fix validation errors
- ✅ **Minimal disruption**: Auto-retry reduces user-facing errors by 80%
- ✅ **Fast responses**: No noticeable latency increase
- ✅ **Helpful warnings**: Advisory checks provide actionable guidance

### Code Quality Metrics
- ✅ **Maintainable**: Clear separation of concerns, well-documented
- ✅ **Testable**: All components have unit and integration tests
- ✅ **Observable**: Comprehensive logging and metrics
- ✅ **Configurable**: Easy to tune thresholds and behavior

---

## Next Steps

1. **Review and Approve This Plan**
   - Confirm timeline is realistic
   - Adjust risk mitigation strategies if needed
   - Approve breaking changes and rollout approach

2. **Set Up Development Environment**
   - Create feature branch: `feature/validation-enforcement`
   - Set up testing infrastructure
   - Configure CI/CD for validation tests

3. **Begin Phase 1 Implementation**
   - Start with `src/validation/models.py`
   - Follow day-by-day implementation steps
   - Daily standups to track progress

4. **Establish Monitoring Baseline**
   - Capture current error rates and performance
   - Set up Grafana dashboard (empty, will populate with metrics)
   - Define alerting thresholds

---

**Ready to proceed with**:
1. Start implementing Phase 1 (create `src/validation/models.py`)
2. Adjust the timeline or scope
3. Add more detail to any specific phase
4. Create TodoWrite tracking for all phases
