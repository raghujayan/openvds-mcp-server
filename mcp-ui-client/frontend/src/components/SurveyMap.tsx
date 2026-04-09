import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { RefreshCw, ZoomIn, ZoomOut, Crosshair } from 'lucide-react';

interface GeoLocation {
  lat: number;
  lon: number;
}

interface VDSSurvey {
  id: string;
  file_path: string;
  dimensions: number;
  volume_type?: string;
  file_size?: number;
  geo_location: GeoLocation;
}

interface WellMarker {
  id: string;
  name: string;
  lat: number | null;
  lon: number | null;
}

interface SurveyMapProps {
  onSurveySelect?: (surveyId: string, surveyName: string) => void;
  onWellSelect?: (wellName: string) => void;
  height?: string;
}

interface Cluster {
  id: string;
  lat: number;
  lon: number;
  count: number;
  surveys: VDSSurvey[];
}

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

/**
 * SurveyMap - Custom React map with OpenStreetMap tiles (FREE FOREVER)
 */
export const SurveyMap: React.FC<SurveyMapProps> = ({
  onSurveySelect,
  onWellSelect,
  height = '100%'
}) => {
  const [surveys, setSurveys] = useState<VDSSurvey[]>([]);
  const [wells, setWells] = useState<WellMarker[]>([]);
  const [showWells, setShowWells] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedSurvey, setSelectedSurvey] = useState<VDSSurvey | null>(null);
  const [selectedWell, setSelectedWell] = useState<WellMarker | null>(null);
  const [hoveredCluster, setHoveredCluster] = useState<Cluster | null>(null);
  const [hoveredWell, setHoveredWell] = useState<WellMarker | null>(null);
  const [tooltipPos, setTooltipPos] = useState<{x: number, y: number} | null>(null);
  
  // Map state
  const [zoom, setZoom] = useState(2);
  const [center, setCenter] = useState<[number, number]>([20, 0]);
  const containerRef = useRef<HTMLDivElement>(null);

  // Fetch from backend API (proxies to ES)
  const fetchSurveys = useCallback(async () => {
    setLoading(true);
    setError(null);
    
    try {
      const response = await fetch(`${API_BASE}/api/surveys/geo`);
      if (!response.ok) {
        throw new Error(`API error: ${response.status}`);
      }
      const data = await response.json();
      setSurveys(data.surveys || []);
    } catch (err) {
      console.error('Error fetching surveys:', err);
      setError('Failed to load survey data. Make sure the backend is running.');
    } finally {
      setLoading(false);
    }
  }, []);

  // Fetch wells from OSDU
  const fetchWells = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE}/api/wells/geo`);
      if (response.ok) {
        const data = await response.json();
        setWells(data.wells || []);
      }
    } catch (err) {
      console.warn('Failed to fetch wells:', err);
    }
  }, []);

  useEffect(() => {
    fetchSurveys();
    fetchWells();
  }, [fetchSurveys, fetchWells]);

  // Wells with valid coordinates for rendering
  const renderedWells = useMemo(
    () => wells.filter((w) => w.lat !== null && w.lon !== null),
    [wells]
  );

  // Cluster surveys based on zoom
  const clusters = useMemo(() => {
    if (surveys.length === 0) return [];
    
    const gridSize = Math.max(3, 40 / Math.pow(2, zoom / 2));
    const clusterMap = new Map<string, Cluster>();
    
    surveys.forEach(survey => {
      if (!survey.geo_location) return;
      
      const lat = survey.geo_location.lat;
      const lon = survey.geo_location.lon;
      
      const gridLat = Math.floor(lat / gridSize) * gridSize;
      const gridLon = Math.floor(lon / gridSize) * gridSize;
      const key = `${gridLat},${gridLon}`;
      
      if (clusterMap.has(key)) {
        const cluster = clusterMap.get(key)!;
        cluster.count++;
        cluster.surveys.push(survey);
        cluster.lat = (cluster.lat * (cluster.count - 1) + lat) / cluster.count;
        cluster.lon = (cluster.lon * (cluster.count - 1) + lon) / cluster.count;
      } else {
        clusterMap.set(key, { id: key, lat, lon, count: 1, surveys: [survey] });
      }
    });
    
    return Array.from(clusterMap.values());
  }, [surveys, zoom]);

  const getDimensionColor = (dimensions: number) => {
    switch (dimensions) {
      case 2: return '#3b82f6';
      case 3: return '#10b981';
      case 4: return '#f59e0b';
      default: return '#6b7280';
    }
  };

  const handleClusterClick = (cluster: Cluster, e: React.MouseEvent) => {
    e.stopPropagation();
    if (cluster.count === 1) {
      const survey = cluster.surveys[0];
      setSelectedSurvey(survey);
    } else {
      setCenter([cluster.lat, cluster.lon]);
      setZoom(Math.min(zoom + 2, 10));
    }
  };

  // Mouse drag
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState<{ x: number; y: number; centerLat: number; centerLon: number } | null>(null);

  const handleMouseDown = (e: React.MouseEvent) => {
    if (e.target !== containerRef.current && !(e.target as HTMLElement).classList.contains('map-bg')) return;
    setIsDragging(true);
    setDragStart({ x: e.clientX, y: e.clientY, centerLat: center[0], centerLon: center[1] });
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (isDragging && dragStart) {
      const dx = e.clientX - dragStart.x;
      const dy = e.clientY - dragStart.y;
      const scale = 180 / (256 * Math.pow(2, zoom - 1));
      setCenter([
        Math.max(-85, Math.min(85, dragStart.centerLat + dy * scale)),
        dragStart.centerLon - dx * scale
      ]);
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
    setDragStart(null);
  };

  const handleWheel = (e: React.WheelEvent) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? -0.3 : 0.3;
    setZoom(Math.max(1, Math.min(10, zoom + delta)));
  };

  const formatSize = (bytes?: number) => {
    if (!bytes) return 'Unknown';
    if (bytes > 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
    if (bytes > 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
    return `${(bytes / 1e3).toFixed(1)} KB`;
  };

  // Calculate tile parameters for OpenStreetMap
  const tileZoom = Math.floor(zoom);
  const numTiles = Math.pow(2, tileZoom);
  
  // Convert lat/lon to tile coordinates
  const lonToTileX = (lon: number) => ((lon + 180) / 360) * numTiles;
  const latToTileY = (lat: number) => {
    const latRad = lat * Math.PI / 180;
    return (1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2 * numTiles;
  };

  // Convert pixel coordinates to lat/lon
  const pixelToLatLon = (px: number, py: number, width: number, height: number) => {
    const centerTileX = lonToTileX(center[1]);
    const centerTileY = latToTileY(center[0]);
    
    const tileX = centerTileX + (px - width / 2) / 256;
    const tileY = centerTileY + (py - height / 2) / 256;
    
    const lon = (tileX / numTiles) * 360 - 180;
    const latRad = Math.atan(Math.sinh(Math.PI * (1 - 2 * tileY / numTiles)));
    const lat = latRad * 180 / Math.PI;
    
    return { lat, lon };
  };

  // Convert lat/lon to pixel position
  const latLonToPixel = (lat: number, lon: number, width: number, height: number) => {
    const centerTileX = lonToTileX(center[1]);
    const centerTileY = latToTileY(center[0]);
    const pointTileX = lonToTileX(lon);
    const pointTileY = latToTileY(lat);
    
    const x = width / 2 + (pointTileX - centerTileX) * 256;
    const y = height / 2 + (pointTileY - centerTileY) * 256;
    
    return { x, y };
  };

  // Generate tile URLs for visible area
  const getTiles = useCallback((width: number, height: number) => {
    const tiles: { x: number; y: number; url: string; left: number; top: number }[] = [];
    
    const centerTileX = lonToTileX(center[1]);
    const centerTileY = latToTileY(center[0]);
    
    const tilesX = Math.ceil(width / 256) + 2;
    const tilesY = Math.ceil(height / 256) + 2;
    
    for (let dx = -Math.floor(tilesX / 2); dx <= Math.floor(tilesX / 2); dx++) {
      for (let dy = -Math.floor(tilesY / 2); dy <= Math.floor(tilesY / 2); dy++) {
        const tileX = Math.floor(centerTileX) + dx;
        const tileY = Math.floor(centerTileY) + dy;
        
        // Wrap X coordinate
        const wrappedX = ((tileX % numTiles) + numTiles) % numTiles;
        
        // Skip invalid Y
        if (tileY < 0 || tileY >= numTiles) continue;
        
        const left = width / 2 + (tileX - centerTileX) * 256;
        const top = height / 2 + (tileY - centerTileY) * 256;
        
        tiles.push({
          x: wrappedX,
          y: tileY,
          url: `https://tile.openstreetmap.org/${tileZoom}/${wrappedX}/${tileY}.png`,
          left,
          top
        });
      }
    }
    
    return tiles;
  }, [center, tileZoom, numTiles]);

  const [containerSize, setContainerSize] = useState({ width: 800, height: 600 });
  
  useEffect(() => {
    const updateSize = () => {
      if (containerRef.current) {
        setContainerSize({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight
        });
      }
    };
    updateSize();
    window.addEventListener('resize', updateSize);
    return () => window.removeEventListener('resize', updateSize);
  }, []);

  const tiles = getTiles(containerSize.width, containerSize.height);

  return (
    <div style={{ height, display: 'flex', flexDirection: 'column', backgroundColor: '#1a1d21' }}>
      {/* Controls */}
      <div style={{
        padding: '8px 12px',
        backgroundColor: '#2c323a',
        borderBottom: '1px solid rgba(255,255,255,0.1)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ color: '#cedfe7', fontSize: '14px', fontWeight: 500 }}>
            🗺️ Survey Map
          </span>
          <span style={{ color: '#9ca3af', fontSize: '13px' }}>
            {loading ? 'Loading...' : `${surveys.length} surveys`}
          </span>
          {wells.length > 0 && (
            <button
              onClick={() => setShowWells(!showWells)}
              style={{
                padding: '2px 8px',
                backgroundColor: showWells ? '#006064' : '#3a4149',
                border: `1px solid ${showWells ? '#00e5ff' : 'rgba(255,255,255,0.1)'}`,
                borderRadius: '12px',
                color: showWells ? '#00e5ff' : '#6b7280',
                cursor: 'pointer',
                fontSize: '12px',
                transition: 'all 0.15s',
              }}
            >
              {renderedWells.length} wells
            </button>
          )}
        </div>
        
        <div style={{ display: 'flex', gap: '4px' }}>
          <button onClick={() => setZoom(Math.min(10, zoom + 1))}
            style={{ padding: '4px 8px', backgroundColor: '#3a4149', border: 'none', borderRadius: '4px', color: '#cedfe7', cursor: 'pointer' }}>
            <ZoomIn size={16} />
          </button>
          <button onClick={() => setZoom(Math.max(1, zoom - 1))}
            style={{ padding: '4px 8px', backgroundColor: '#3a4149', border: 'none', borderRadius: '4px', color: '#cedfe7', cursor: 'pointer' }}>
            <ZoomOut size={16} />
          </button>
          <button onClick={() => { setZoom(2); setCenter([20, 0]); }}
            style={{ padding: '4px 8px', backgroundColor: '#3a4149', border: 'none', borderRadius: '4px', color: '#cedfe7', cursor: 'pointer' }}>
            <Crosshair size={16} />
          </button>
          <button onClick={fetchSurveys}
            style={{ padding: '4px 8px', backgroundColor: '#3a4149', border: 'none', borderRadius: '4px', color: '#cedfe7', cursor: 'pointer' }}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>
      </div>

      {/* Map Container */}
      <div
        ref={containerRef}
        className="map-bg"
        style={{ 
          flex: 1, 
          position: 'relative', 
          overflow: 'hidden', 
          cursor: isDragging ? 'grabbing' : 'grab',
          userSelect: 'none',
          backgroundColor: '#a5bfdd'
        }}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
        onWheel={handleWheel}
      >
        {/* OpenStreetMap Tiles */}
        {tiles.map((tile, i) => (
          <img
            key={`${tile.x}-${tile.y}-${tileZoom}`}
            src={tile.url}
            alt=""
            style={{
              position: 'absolute',
              left: tile.left,
              top: tile.top,
              width: 256,
              height: 256,
              pointerEvents: 'none',
              imageRendering: 'auto'
            }}
            draggable={false}
          />
        ))}

        {/* Survey Markers */}
        {clusters.map(cluster => {
          const pos = latLonToPixel(cluster.lat, cluster.lon, containerSize.width, containerSize.height);
          
          // Skip if off screen
          if (pos.x < -50 || pos.x > containerSize.width + 50 || 
              pos.y < -50 || pos.y > containerSize.height + 50) return null;
          
          const dimensionCounts = cluster.surveys.reduce((acc, s) => {
            acc[s.dimensions] = (acc[s.dimensions] || 0) + 1;
            return acc;
          }, {} as Record<number, number>);
          const dominantDim = Object.entries(dimensionCounts).sort((a, b) => b[1] - a[1])[0]?.[0] || '3';
          const color = getDimensionColor(Number(dominantDim));
          const size = cluster.count === 1 ? 14 : Math.min(40, 16 + Math.sqrt(cluster.count) * 4);
          
          return (
            <div
              key={cluster.id}
              style={{
                position: 'absolute',
                left: pos.x - size / 2,
                top: pos.y - size / 2,
                width: size,
                height: size,
                borderRadius: '50%',
                backgroundColor: color,
                border: '2px solid white',
                boxShadow: '0 2px 8px rgba(0,0,0,0.4)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: size > 20 ? '11px' : '9px',
                fontWeight: 'bold',
                color: 'white',
                zIndex: 10,
                transition: 'transform 0.1s',
              }}
              onClick={(e) => handleClusterClick(cluster, e)}
              onMouseEnter={(e) => {
                setHoveredCluster(cluster);
                setTooltipPos({ x: e.clientX, y: e.clientY });
              }}
              onMouseLeave={() => {
                setHoveredCluster(null);
                setTooltipPos(null);
              }}
            >
              {cluster.count > 1 && cluster.count}
            </div>
          );
        })}

        {/* Well Markers — diamond shape, cyan */}
        {showWells && renderedWells.map(well => {
          const pos = latLonToPixel(well.lat!, well.lon!, containerSize.width, containerSize.height);
          if (pos.x < -50 || pos.x > containerSize.width + 50 ||
              pos.y < -50 || pos.y > containerSize.height + 50) return null;

          const isSelected = selectedWell?.id === well.id;
          const size = 12;
          return (
            <div
              key={`well-${well.id}`}
              style={{
                position: 'absolute',
                left: pos.x - size / 2,
                top: pos.y - size / 2,
                width: size,
                height: size,
                backgroundColor: isSelected ? '#ffffff' : '#00e5ff',
                border: `2px solid ${isSelected ? '#00e5ff' : '#006064'}`,
                transform: 'rotate(45deg)',
                cursor: 'pointer',
                zIndex: 15,
                boxShadow: '0 1px 4px rgba(0,0,0,0.5)',
              }}
              onClick={(e) => {
                e.stopPropagation();
                setSelectedWell(isSelected ? null : well);
                setSelectedSurvey(null);
              }}
              onMouseEnter={(e) => {
                setHoveredWell(well);
                setTooltipPos({ x: e.clientX, y: e.clientY });
              }}
              onMouseLeave={() => {
                setHoveredWell(null);
                setTooltipPos(null);
              }}
            />
          );
        })}

        {/* Well Popup */}
        {selectedWell && (() => {
          const pos = latLonToPixel(selectedWell.lat!, selectedWell.lon!, containerSize.width, containerSize.height);
          return (
            <div style={{
              position: 'absolute',
              left: pos.x + 15,
              top: pos.y - 30,
              backgroundColor: '#1f2937',
              border: '1px solid #00e5ff',
              borderRadius: '8px',
              padding: '12px',
              color: '#cedfe7',
              fontSize: '13px',
              minWidth: '180px',
              zIndex: 20,
              boxShadow: '0 4px 16px rgba(0,0,0,0.5)',
            }}>
              <div style={{ fontWeight: 700, marginBottom: '6px', color: '#00e5ff' }}>
                {selectedWell.name}
              </div>
              <div style={{ fontSize: '11px', color: '#9ca3af', marginBottom: '8px' }}>
                {selectedWell.lat?.toFixed(4)}, {selectedWell.lon?.toFixed(4)}
              </div>
              <button
                onClick={() => {
                  onWellSelect?.(selectedWell.name);
                  setSelectedWell(null);
                }}
                style={{
                  width: '100%',
                  padding: '6px',
                  backgroundColor: '#00838f',
                  color: 'white',
                  border: 'none',
                  borderRadius: '4px',
                  cursor: 'pointer',
                  fontSize: '12px',
                  fontWeight: 600,
                }}
              >
                Extract Trace
              </button>
              <button
                onClick={() => setSelectedWell(null)}
                style={{
                  width: '100%',
                  padding: '4px',
                  backgroundColor: 'transparent',
                  color: '#6b7280',
                  border: 'none',
                  cursor: 'pointer',
                  fontSize: '11px',
                  marginTop: '4px',
                }}
              >
                Close
              </button>
            </div>
          );
        })()}

        {/* Tooltip */}
        {hoveredCluster && tooltipPos && (
          <div style={{
            position: 'fixed',
            left: tooltipPos.x + 15,
            top: tooltipPos.y - 10,
            backgroundColor: '#2c323a',
            border: '1px solid rgba(255,255,255,0.2)',
            borderRadius: '8px',
            padding: '10px 14px',
            color: '#cedfe7',
            fontSize: '13px',
            maxWidth: '280px',
            zIndex: 1000,
            boxShadow: '0 4px 12px rgba(0,0,0,0.4)',
            pointerEvents: 'none'
          }}>
            {hoveredCluster.count === 1 ? (
              <>
                <div style={{ fontWeight: 600, marginBottom: '4px' }}>
                  {hoveredCluster.surveys[0].file_path.split('/').pop()}
                </div>
                <div style={{ fontSize: '12px', color: '#9ca3af' }}>
                  <div>Dimensions: {hoveredCluster.surveys[0].dimensions}D</div>
                  <div>Size: {formatSize(hoveredCluster.surveys[0].file_size)}</div>
                  <div>Location: {hoveredCluster.lat.toFixed(2)}°, {hoveredCluster.lon.toFixed(2)}°</div>
                </div>
                <div style={{ marginTop: '6px', fontSize: '11px', color: '#3b82f6' }}>
                  Click to select
                </div>
              </>
            ) : (
              <>
                <div style={{ fontWeight: 600 }}>{hoveredCluster.count} surveys</div>
                <div style={{ fontSize: '12px', color: '#9ca3af' }}>Click to zoom in</div>
              </>
            )}
          </div>
        )}

        {/* Well Tooltip */}
        {hoveredWell && !hoveredCluster && tooltipPos && (
          <div style={{
            position: 'fixed',
            left: tooltipPos.x + 15,
            top: tooltipPos.y - 10,
            backgroundColor: '#1f2937',
            border: '1px solid #00e5ff',
            borderRadius: '6px',
            padding: '8px 12px',
            color: '#cedfe7',
            fontSize: '12px',
            zIndex: 1000,
            boxShadow: '0 4px 12px rgba(0,0,0,0.4)',
            pointerEvents: 'none'
          }}>
            <div style={{ fontWeight: 600, color: '#00e5ff' }}>{hoveredWell.name}</div>
            <div style={{ fontSize: '11px', color: '#9ca3af' }}>Click for details</div>
          </div>
        )}

        {/* Error */}
        {error && (
          <div style={{
            position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)',
            backgroundColor: 'rgba(239, 68, 68, 0.95)', color: 'white', padding: '16px 24px',
            borderRadius: '8px', fontSize: '14px', textAlign: 'center', zIndex: 100
          }}>
            {error}
            <button onClick={fetchSurveys} style={{
              display: 'block', margin: '12px auto 0', padding: '8px 16px',
              backgroundColor: 'rgba(255,255,255,0.2)', border: 'none', borderRadius: '4px',
              color: 'white', cursor: 'pointer'
            }}>
              Retry
            </button>
          </div>
        )}

        {/* Attribution */}
        <div style={{
          position: 'absolute',
          bottom: 4,
          right: 4,
          fontSize: '10px',
          color: '#666',
          backgroundColor: 'rgba(255,255,255,0.7)',
          padding: '2px 4px',
          borderRadius: '2px'
        }}>
          © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer" style={{ color: '#0066cc' }}>OpenStreetMap</a>
        </div>
      </div>

      {/* Legend */}
      <div style={{
        padding: '8px 12px', backgroundColor: '#2c323a', borderTop: '1px solid rgba(255,255,255,0.1)',
        display: 'flex', justifyContent: 'center', gap: '20px', fontSize: '12px', color: '#9ca3af'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <div style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: '#3b82f6' }} /><span>2D</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <div style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: '#10b981' }} /><span>3D</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <div style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: '#f59e0b' }} /><span>4D</span>
        </div>
        <span style={{ color: '#6b7280' }}>| Drag to pan • Scroll to zoom</span>
      </div>

      {/* Selected Survey */}
      {selectedSurvey && (
        <div style={{
          padding: '12px 16px', backgroundColor: '#1976d2', color: 'white',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center'
        }}>
          <div>
            <div style={{ fontWeight: 600 }}>Selected: {selectedSurvey.file_path.split('/').pop()}</div>
            <div style={{ fontSize: '12px', opacity: 0.9 }}>{selectedSurvey.dimensions}D • {formatSize(selectedSurvey.file_size)}</div>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              onClick={() => onSurveySelect?.(selectedSurvey.id, selectedSurvey.file_path.split('/').pop() || selectedSurvey.id)}
              style={{
                padding: '8px 16px', backgroundColor: 'rgba(255,255,255,0.2)',
                border: '1px solid rgba(255,255,255,0.3)', borderRadius: '6px',
                color: 'white', cursor: 'pointer', fontSize: '13px'
              }}
            >
              Ask about this →
            </button>
            <button
              onClick={() => setSelectedSurvey(null)}
              style={{
                padding: '8px 12px', backgroundColor: 'transparent',
                border: '1px solid rgba(255,255,255,0.3)', borderRadius: '6px',
                color: 'white', cursor: 'pointer', fontSize: '13px'
              }}
            >
              ✕
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default SurveyMap;
