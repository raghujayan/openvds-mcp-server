import React, { useState, useCallback } from 'react';

export interface SurveyBounds {
    surveyId: string;
    inline: { min: number; max: number; current: number; step?: number };
    crossline: { min: number; max: number; current: number; step?: number };
    time: { min: number; max: number; current: number; step?: number };
    timeUnit: 'ms' | 'm';
}

interface SliderRowProps {
    label: string;
    value: number;
    min: number;
    max: number;
    step: number;
    unit: string;
    isActive: boolean;
    isLoading: boolean;
    onChange: (value: number) => void;
    onChangeCommitted: (value: number) => void;
}

const SliderRow: React.FC<SliderRowProps> = ({
    label,
    value,
    min,
    max,
    step,
    unit,
    isActive,
    isLoading,
    onChange,
    onChangeCommitted
}) => {
    const [localValue, setLocalValue] = useState(value);
    const [isDragging, setIsDragging] = useState(false);

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const newValue = Number(e.target.value);
        setLocalValue(newValue);
        onChange(newValue);
    };

    const handleMouseDown = () => {
        setIsDragging(true);
    };

    const handleMouseUp = () => {
        setIsDragging(false);
        onChangeCommitted(localValue);
    };

    // Sync with external value when not dragging
    React.useEffect(() => {
        if (!isDragging) {
            setLocalValue(value);
        }
    }, [value, isDragging]);

    const displayValue = isDragging ? localValue : value;
    const progress = ((displayValue - min) / (max - min)) * 100;

    return (
        <div style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '4px',
            padding: '8px 12px',
            backgroundColor: isActive ? 'rgba(59, 130, 246, 0.15)' : 'transparent',
            borderRadius: '6px',
            border: isActive ? '1px solid rgba(59, 130, 246, 0.3)' : '1px solid transparent',
            transition: 'all 0.2s ease'
        }}>
            <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: '12px'
            }}>
                <span style={{
                    color: isActive ? '#60a5fa' : '#9ca3af',
                    fontWeight: isActive ? 600 : 400,
                    textTransform: 'uppercase',
                    letterSpacing: '0.5px'
                }}>
                    {label}
                </span>
                <span style={{
                    color: '#e5e7eb',
                    fontFamily: 'monospace',
                    fontSize: '13px',
                    fontWeight: 500
                }}>
                    {displayValue.toLocaleString()} {unit}
                </span>
            </div>

            <div style={{ position: 'relative', height: '20px' }}>
                <input
                    type="range"
                    min={min}
                    max={max}
                    step={step}
                    value={displayValue}
                    onChange={handleChange}
                    onMouseDown={handleMouseDown}
                    onMouseUp={handleMouseUp}
                    onTouchStart={handleMouseDown}
                    onTouchEnd={handleMouseUp}
                    disabled={isLoading}
                    style={{
                        width: '100%',
                        height: '6px',
                        appearance: 'none',
                        background: `linear-gradient(to right, #3b82f6 0%, #3b82f6 ${progress}%, #374151 ${progress}%, #374151 100%)`,
                        borderRadius: '3px',
                        cursor: isLoading ? 'wait' : 'pointer',
                        outline: 'none',
                        opacity: isLoading ? 0.5 : 1
                    }}
                />
                {isLoading && isActive && (
                    <div style={{
                        position: 'absolute',
                        right: 0,
                        top: '50%',
                        transform: 'translateY(-50%)',
                        width: '14px',
                        height: '14px',
                        border: '2px solid #3b82f6',
                        borderTopColor: 'transparent',
                        borderRadius: '50%',
                        animation: 'spin 1s linear infinite'
                    }} />
                )}
            </div>

            <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: '10px',
                color: '#6b7280'
            }}>
                <span>{min.toLocaleString()}</span>
                <span>{max.toLocaleString()}</span>
            </div>
        </div>
    );
};

interface SliceControlsProps {
    surveyBounds: SurveyBounds | null;
    onSliceChange: (type: 'inline' | 'crossline' | 'time', value: number) => void;
    isLoading?: boolean;
    activeSliceType?: 'inline' | 'crossline' | 'time' | null;
}

export const SliceControls: React.FC<SliceControlsProps> = ({
    surveyBounds,
    onSliceChange,
    isLoading = false,
    activeSliceType = null
}) => {
    const [previewValues, setPreviewValues] = useState<{
        inline: number;
        crossline: number;
        time: number;
    } | null>(null);

    // Initialize preview values from survey bounds
    React.useEffect(() => {
        if (surveyBounds && !previewValues) {
            setPreviewValues({
                inline: surveyBounds.inline.current,
                crossline: surveyBounds.crossline.current,
                time: surveyBounds.time.current
            });
        }
    }, [surveyBounds, previewValues]);

    const handlePreviewChange = useCallback((type: 'inline' | 'crossline' | 'time', value: number) => {
        setPreviewValues(prev => prev ? { ...prev, [type]: value } : null);
    }, []);

    const handleCommit = useCallback((type: 'inline' | 'crossline' | 'time', value: number) => {
        console.log(`Slice change committed: ${type} = ${value}`);
        onSliceChange(type, value);
    }, [onSliceChange]);

    if (!surveyBounds) {
        return (
            <div style={{
                padding: '16px',
                color: '#9ca3af',
                fontSize: '13px',
                textAlign: 'center'
            }}>
                <div style={{ marginBottom: '8px' }}>No survey loaded</div>
                <div style={{ fontSize: '11px', color: '#6b7280' }}>
                    Extract a slice to enable navigation
                </div>
            </div>
        );
    }

    const values = previewValues || {
        inline: surveyBounds.inline.current,
        crossline: surveyBounds.crossline.current,
        time: surveyBounds.time.current
    };

    return (
        <div style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
            padding: '12px',
            backgroundColor: '#1f2937',
            borderRadius: '8px',
            border: '1px solid #374151'
        }}>
            <div style={{
                fontSize: '11px',
                color: '#9ca3af',
                textTransform: 'uppercase',
                letterSpacing: '1px',
                marginBottom: '4px',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center'
            }}>
                <span>Slice Navigation</span>
                <span style={{
                    fontSize: '10px',
                    color: '#6b7280',
                    fontFamily: 'monospace'
                }}>
                    {surveyBounds.surveyId.substring(0, 20)}...
                </span>
            </div>

            <SliderRow
                label="Inline"
                value={values.inline}
                min={surveyBounds.inline.min}
                max={surveyBounds.inline.max}
                step={surveyBounds.inline.step || 1}
                unit=""
                isActive={activeSliceType === 'inline'}
                isLoading={isLoading && activeSliceType === 'inline'}
                onChange={(v) => handlePreviewChange('inline', v)}
                onChangeCommitted={(v) => handleCommit('inline', v)}
            />

            <SliderRow
                label="Crossline"
                value={values.crossline}
                min={surveyBounds.crossline.min}
                max={surveyBounds.crossline.max}
                step={surveyBounds.crossline.step || 1}
                unit=""
                isActive={activeSliceType === 'crossline'}
                isLoading={isLoading && activeSliceType === 'crossline'}
                onChange={(v) => handlePreviewChange('crossline', v)}
                onChangeCommitted={(v) => handleCommit('crossline', v)}
            />

            <SliderRow
                label={surveyBounds.timeUnit === 'ms' ? 'Time' : 'Depth'}
                value={values.time}
                min={surveyBounds.time.min}
                max={surveyBounds.time.max}
                step={surveyBounds.time.step || 4}
                unit={surveyBounds.timeUnit}
                isActive={activeSliceType === 'time'}
                isLoading={isLoading && activeSliceType === 'time'}
                onChange={(v) => handlePreviewChange('time', v)}
                onChangeCommitted={(v) => handleCommit('time', v)}
            />

            <style>{`
        @keyframes spin {
          from { transform: translateY(-50%) rotate(0deg); }
          to { transform: translateY(-50%) rotate(360deg); }
        }
        input[type="range"]::-webkit-slider-thumb {
          appearance: none;
          width: 14px;
          height: 14px;
          background: #3b82f6;
          border-radius: 50%;
          cursor: pointer;
          border: 2px solid #1f2937;
          box-shadow: 0 2px 4px rgba(0,0,0,0.3);
        }
        input[type="range"]::-moz-range-thumb {
          width: 14px;
          height: 14px;
          background: #3b82f6;
          border-radius: 50%;
          cursor: pointer;
          border: 2px solid #1f2937;
          box-shadow: 0 2px 4px rgba(0,0,0,0.3);
        }
        input[type="range"]:disabled::-webkit-slider-thumb {
          cursor: wait;
        }
      `}</style>
        </div>
    );
};
